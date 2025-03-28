import jwt
from cryptography.hazmat.primitives import serialization
import time
import secrets

key_name       = "organizations/51f64fce-ad8c-4642-9d46-a115c744948e/apiKeys/5d7e6fd6-b099-4527-b818-9f8468ce0a40"
key_secret     = "-----BEGIN EC PRIVATE KEY-----\nMHcCAQEEICR4zjTWUHhAUf4SQqdcIOoajx7BNOTN+OUMo+nZjlogoAoGCCqGSM49\nAwEHoUQDQgAE83G54pj37i7ySyoVLqIl8jdJn1DzwpbA2r2QsC9gGd9qDium+jjr\n6K4yy9aOtydB2GBwJ/R+/gOPwmC3A5beDw==\n-----END EC PRIVATE KEY-----\n"
request_method = "GET"
request_host   = "api.coinbase.com"
request_path   = "/api/v3/brokerage/products/BTC-USD/candles"
def build_jwt(uri):
    private_key_bytes = key_secret.encode('utf-8')
    private_key = serialization.load_pem_private_key(private_key_bytes, password=None)
    jwt_payload = {
        'sub': key_name,
        'iss': "cdp",
        'nbf': int(time.time()),
        'exp': int(time.time()) + 3600,  # Increased expire time to 1 hour
        'uri': uri,
    }
    jwt_token = jwt.encode(
        jwt_payload,
        private_key,
        algorithm='ES256',
        headers={'kid': key_name, 'nonce': secrets.token_hex()},
    )
    return jwt_token
# def main():
#     uri = f"{request_method} {request_host}{request_path}"
#     jwt_token = build_jwt(uri)
#     with open("jwt_token.txt", "w") as f:
#         f.write(jwt_token)
#     print(jwt_token)
# if __name__ == "__main__":
#     main()