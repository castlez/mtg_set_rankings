"""
Ranks MTG sets by the average price of their 10 most expensive cards, split by
the kind of booster the cards can actually be opened in.

Prices come from Scryfall, booster contents come from MTGJSON.

To refresh prices:            delete all_cards.json and bk1_res.json
To refresh booster contents:  delete booster_map.json (do this for new sets)

TODO standard deviation so you can see if a
sets price is propped up by only a couple cards
"""
import requests
import gzip
import json
import os
import sys

all_cards_path = "./all_cards.json"
bulk_manifest_path = "./bk1_res.json"
booster_map_path = "./booster_map.json"
price_data_path = "./price_data.json"
failed_path = "./failed.json"
not_in_boosters_path = "./not_in_boosters.json"
ranked_path = "./ranked.json"
sets_summary_path = "./sets_summary.json"
mtgjson_url = "https://mtgjson.com/api/v5/AllPrintings.json.gz"
headers = {
    "User-Agent": "CastleMTGApp/1.0",  # any name/version that identifies your app
    "Accept": "application/json",
}

# MTGJSON booster type -> ranking group. Types not listed here (arena,
# prerelease, jumpstart, box-topper, bundle-promo, ...) are ignored.
# "default" is what sets from before the draft/set/collector split use.
booster_groups = {
    "play": "play/set/draft",
    "set": "play/set/draft",
    "draft": "play/set/draft",
    "default": "play/set/draft",
    "collector": "collector",
    "collector-special": "collector",
}
group_names = ["play/set/draft", "collector"]


def write_json(path, data):
    with open(path, 'w') as f:
        f.write(json.dumps(data, indent=2))
    print(f"{path} written..")


def read_json(path):
    with open(path, 'r') as f:
        return json.loads(f.read())


def parse_bulk_file(raw):
    """Parse a Scryfall bulk file: JSONL or a plain JSON array, gzipped or not."""
    if raw[:2] == b"\x1f\x8b":  # gzip magic number
        raw = gzip.decompress(raw)
    if raw.lstrip()[:1] == b"[":
        return json.loads(raw)
    return [json.loads(line) for line in raw.split(b"\n") if line.strip()]


def download_booster_map():
    """
    Boil MTGJSON's huge AllPrintings file down to just what we need:
    {set code: {"name": ..., "groups": {group: {"scryfall id|finish": [booster types]}}}}
    """
    print(f"Downloading booster contents from {mtgjson_url} (large, be patient)...")
    res = requests.get(mtgjson_url, headers=headers, timeout=600)
    res.raise_for_status()
    raw = res.content
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    sets = json.loads(raw)["data"]

    # booster sheets can contain cards from other sets (The List, Special
    # Guests, commander cards), so the uuid lookup has to cover every set
    scryfall_ids = {
        card["uuid"]: card["identifiers"].get("scryfallId")
        for sdata in sets.values()
        for card in sdata["cards"]
    }

    booster_map = {}
    unknown_cards = 0
    for code, sdata in sets.items():
        groups = {}
        for booster_type, config in (sdata.get("booster") or {}).items():
            group = booster_groups.get(booster_type)
            if not group:
                continue
            used_sheets = {s for pack in config["boosters"] for s in pack["contents"]}
            for sheet_name in used_sheets:
                sheet = config["sheets"][sheet_name]
                if "etched" in sheet_name.lower():
                    finish = "etched"
                else:
                    finish = "foil" if sheet.get("foil") else "nonfoil"
                for uuid in sheet["cards"]:
                    if not scryfall_ids.get(uuid):
                        unknown_cards += 1
                        continue
                    key = f"{scryfall_ids[uuid]}|{finish}"
                    found_in = groups.setdefault(group, {}).setdefault(key, [])
                    if booster_type not in found_in:
                        found_in.append(booster_type)
        if groups:
            booster_map[code] = {"name": sdata["name"], "groups": groups}
    if unknown_cards:
        print(f"WARNING skipped {unknown_cards} booster entries with no Scryfall id")
    return booster_map


def get_price(cdata, finish):
    """Returns (price, finish). Foil-only-as-etched cards use the etched price."""
    fields = {
        "nonfoil": [("usd", "nonfoil")],
        "foil": [("usd_foil", "foil"), ("usd_etched", "etched")],
        "etched": [("usd_etched", "etched"), ("usd_foil", "foil")],
    }
    for field, actual_finish in fields[finish]:
        price = cdata["prices"].get(field)
        if price is not None:
            return float(price), actual_finish
    return None, finish


def card_label(cdata, finish, pack_set_code):
    label = f"{cdata['name']}({cdata['collector_number']})"
    if cdata["set"].upper() != pack_set_code:
        label += f" [{cdata['set'].upper()}]"  # card from another set
    if finish != "nonfoil":
        label += f" [{finish}]"
    return label


# booster contents (done first so the huge file is out of memory before the cards load)
if not os.path.exists(booster_map_path):
    print(f"Missing {booster_map_path}, attempting to populate...")
    booster_map = download_booster_map()
    if not booster_map:
        print("ERROR no booster contents found in the MTGJSON file")
        sys.exit(-1)
    write_json(booster_map_path, booster_map)
else:
    booster_map = read_json(booster_map_path)
print("Booster contents loaded")

# card prices
all_cards = None
if not os.path.exists(all_cards_path):
    print(f"Missing {all_cards_path}, attempting to populate...")
    if not os.path.exists(bulk_manifest_path):
        print(f"Didnt find {bulk_manifest_path}, downloading bulk manifest and saving it...")
        res = requests.get("https://api.scryfall.com/bulk-data", headers=headers, timeout=30)
        res.raise_for_status()
        write_json(bulk_manifest_path, res.json())

    bk1 = read_json(bulk_manifest_path)
    print("bulk manifest loaded, extracting bulk data uri...")
    for bulk in bk1["data"]:
        if bulk["type"] == "default_cards":
            # Scryfall renamed download_uri to jsonl_download_uri in 2026
            download_uri = bulk.get("jsonl_download_uri") or bulk["download_uri"]
            print(f"Found default cards list, downloading all cards from {download_uri}")
            res = requests.get(download_uri, headers=headers, timeout=300)
            res.raise_for_status()
            all_cards = parse_bulk_file(res.content)
            write_json(all_cards_path, all_cards)
            break
else:
    all_cards = read_json(all_cards_path)
if not all_cards:
    print(f"ERROR something went wrong populating or loading {all_cards_path}")
    sys.exit(-1)

# now we have every card in mtg in cards_by_id
cards_by_id = {cdata["id"]: cdata for cdata in all_cards}
print("Card data loaded")

# price every card in every booster group
price_data = {}
failed_cards = {}
openable = {}  # set code -> ids of cards you can open in that set's boosters
for code, sdata in booster_map.items():
    set_label = f"{sdata['name']} ({code})"
    for group, contents in sdata["groups"].items():
        prices = {}
        failed = {}
        for key, found_in in contents.items():
            scryfall_id, finish = key.split("|")
            openable.setdefault(code, set()).add(scryfall_id)
            cdata = cards_by_id.get(scryfall_id)
            if not cdata:
                failed[key] = {"reason": "not in Scryfall default cards"}
                continue
            price, finish = get_price(cdata, finish)
            url = cdata["scryfall_uri"].split("?")[0]
            label = card_label(cdata, finish, code)
            if price is None:
                failed[label] = {"reason": "no USD price", "url": url}
                continue
            if label in prices:  # same card and finish via two different sheets
                found_in = prices[label]["found_in"] + found_in
            prices[label] = {"price": price, "found_in": sorted(set(found_in)), "url": url}
        if prices:
            price_data.setdefault(set_label, {})[group] = prices
        if failed:
            failed_cards.setdefault(set_label, {})[group] = failed
write_json(price_data_path, price_data)
write_json(failed_path, failed_cards)

# cards that belong to a set with boosters but can't be opened in them (promos etc)
not_in_boosters = {}
for cdata in all_cards:
    code = cdata["set"].upper()
    if code not in booster_map or cdata["id"] in openable[code]:
        continue
    prices = [float(cdata["prices"][field]) for field in ("usd", "usd_foil", "usd_etched")
              if cdata["prices"].get(field) is not None]
    if prices:
        set_label = f"{booster_map[code]['name']} ({code})"
        not_in_boosters.setdefault(set_label, {})[card_label(cdata, "nonfoil", code)] = {
            "price": max(prices),
            "url": cdata["scryfall_uri"].split("?")[0],
        }
for set_label, cards in not_in_boosters.items():
    not_in_boosters[set_label] = dict(
        sorted(cards.items(), key=lambda item: item[1]["price"], reverse=True)
    )
write_json(not_in_boosters_path, not_in_boosters)

# top 10 per set per booster group
rank_data = {
    set_label: {
        group: dict(sorted(groups[group].items(),
                           key=lambda item: item[1]["price"],
                           reverse=True)[:10])
        for group in group_names if group in groups
    }
    for set_label, groups in price_data.items()
}
write_json(ranked_path, rank_data)

# average of the top 10, one ranking per booster group
sets_summaries = {}
for group in group_names:
    averages = {
        set_label: round(sum(card["price"] for card in groups[group].values()) / 10.0, 2)
        for set_label, groups in rank_data.items() if group in groups
    }
    sets_summaries[group] = dict(
        sorted(averages.items(), key=lambda item: item[1], reverse=True)
    )
write_json(sets_summary_path, sets_summaries)