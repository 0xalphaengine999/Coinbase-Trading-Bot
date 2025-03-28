import http.client
import json

# Replace with your actual JWT token
with open("jwt_token.txt", "r") as f:
    jwt_token = f.read()

print(jwt_token)


conn = http.client.HTTPSConnection("api.coinbase.com")
payload = ''
headers = {
  'Content-Type': 'application/json',
    'Authorization': f'Bearer {jwt_token}'
}
conn.request("GET", "/api/v3/brokerage/products/BTC-USD/candles", payload, headers)
# conn.request("GET", "/api/v3/brokerage/accounts", payload, headers)

res = conn.getresponse()
data = res.read()
print(data.decode("utf-8"))