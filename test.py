import requests
import json
url = "https://api.coinbase.com/api/v3/brokerage/market/products"
response = requests.get(url)

if response.status_code == 200:
    data = response.json()
    for product in data.get("products", []):
        print(product["product_id"], "-", product.get("product_type", ""))

    with open("products.json", "w") as f:
        json.dump(data.get("products", []), f, indent=4)
    

else:
    print("Failed to retrieve products:", response.status_code)