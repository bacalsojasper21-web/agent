# agent python agent.py --niche "home gadgets"
python agent.py --niche beauty --platform tiktok --products 5
python agent.py --niche "pet products" --persona "college student from Quezon City"
python agent.py            # asks for a niche interactively

# Rank products against your own affiliate results
python agent.py --niche "home gadgets" --data my_exports/
python agent.py --niche beauty --data sample_data/sample_affiliate.csv
