"""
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
price_data_path = "./price_data.json"
ranked_path = "./ranked.json"
sets_summary_path = "./sets_summary.json"
headers = {
    "User-Agent": "CastleMTGApp/1.0",  # any name/version that identifies your app
    "Accept": "application/json",
}


def parse_bulk_file(raw):
    """Parse a Scryfall bulk file: JSONL or a plain JSON array, gzipped or not."""
    if raw[:2] == b"\x1f\x8b":  # gzip magic number
        raw = gzip.decompress(raw)
    if raw.lstrip()[:1] == b"[":
        return json.loads(raw)
    return [json.loads(line) for line in raw.split(b"\n") if line.strip()]


all_cards = None
if not os.path.exists(all_cards_path):
    print(f"Missing {all_cards_path}, attempting to populate...")
    if not os.path.exists(bulk_manifest_path):
        print(f"Didnt find {bulk_manifest_path}, downloading bulk manifest and saving it...")
        res = requests.get("https://api.scryfall.com/bulk-data", headers=headers, timeout=30)
        res.raise_for_status()
        bk1 = res.json()
        print(bk1)
        with open(bulk_manifest_path, 'w') as f:
            f.write(json.dumps(bk1, indent=2))

    with open(bulk_manifest_path, 'r') as f:
        bk1 = json.loads(f.read())

    print("bulk manifest loaded from bk1_res.json")
    print("extracting bulk data uri...")
    all_cards = None
    for bulk in bk1["data"]:
        if bulk["type"] == "default_cards":
            # Scryfall renamed download_uri to jsonl_download_uri in 2026
            download_uri = bulk.get("jsonl_download_uri") or bulk["download_uri"]
            print(f"Found default cards list, downloading all cards from {download_uri}")
            res = requests.get(download_uri, headers=headers, timeout=300)
            res.raise_for_status()
            all_cards = parse_bulk_file(res.content)
            with open(all_cards_path, 'w') as f:
                f.write(json.dumps(all_cards, indent=2))
            print(f"all_cards.json written")
            break

else:
    with open(all_cards_path, 'r') as f:
        all_cards = json.loads(f.read())
if not all_cards:
    print(f"ERROR something went wrong populating or loading {all_cards_path}")
    sys.exit(-1)

# now we have every card in mtg in all_cards
if not os.path.exists(price_data_path):
    price_data = {}
    failed_cards = {}
    for cdata in all_cards:
        cname = cdata['name'] + "(" + cdata['collector_number'] + ")"
        sname = cdata['set_name']
        if not sname in price_data.keys():
            price_data[sname] = {}
            failed_cards[sname] = {}
        try:
            price_data[sname][cname] = {
                    "price": float(cdata['prices']['usd']),
                    "url": cdata['scryfall_uri'].split("?")[0]
            }
        except Exception as e:
            failed_cards[sname][cname] = {
                    "price": cdata['prices']['usd'],
                    "url": cdata['scryfall_uri'].split("?")[0]
            }
    with open(price_data_path, 'w') as f:
        f.write(json.dumps(price_data, indent=2))
    with open("failed.json", 'w') as f:
        f.write(json.dumps(failed_cards, indent=2))
    print(f"{price_data_path} written..")
    print("failed.json written..")
else:
    with open(price_data_path, 'r') as f:
        price_data = json.loads(f.read())
print("Price data loaded")

rank_data = {}
if not os.path.exists(ranked_path):
    for sname, sdata in price_data.items():
        rank_data[sname] = {
                card_name: card_info 
                for card_name, card_info in sorted(sdata.items(), 
                                                   key=lambda item: item[1]["price"], 
                                                   reverse=True)[:10]
        }

    with open(ranked_path, 'w') as f:
        f.write(json.dumps(rank_data, indent=2))
else:
    with open(ranked_path, 'r') as f:
        rank_data = json.loads(f.read())

print("rank_data loaded, generating sets_ranked.json...")
sets_summaries = {}
for sname in rank_data:
    if rank_data[sname]:
        sets_summaries[sname] = round(sum([rank_data[sname][cname]['price'] 
                                     for cname in rank_data[sname]]) / 10.0, 2)
sets_summaries = dict(
    sorted(sets_summaries.items(), key=lambda item: item[1], reverse=True)
)

with open(sets_summary_path, 'w') as f:
    f.write(json.dumps(sets_summaries, indent=2))