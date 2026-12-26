# mtg_set_rankings
run it 
```
python -m venv venv
.\venv\Scripts\activate.ps1
pip install requests
python mtg_rankings.py
```

Files Generated
- `sets_summary.json`: all sets ranked by the summation of the top 10 most expensive cards
- `ranked.json`: the top 10 most expensive cards in each set 