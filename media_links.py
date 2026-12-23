"""One-time, read-only: finds the video behind each listed ad. Only GET calls to the ads API; result is encrypted before it is saved."""
import os, json, base64, urllib.request, urllib.parse, urllib.error
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes, serialization
PUB = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAoVvvIUcLkWv0r5Owh128
dMZogTToTFU0ZyY9fjxYWILullyxWUgKWeFykuSbgwi9vIFw9yu6x7b1JD6WJTwo
QpglXzZ14rnl16qcXv5E8WOXOThAP2OwdMQMHk3l9mF39oUYHzlfUgHEqdIG8WBC
L7gfOtOIBF0rQS7ctzNZUMHTkTvvPokZYGm+qbnl+TDxNsYRu+E/vypZtYnYafuV
TCLll/N/SLhTRKWnz7fxf41O4vcoXFTJvbpxhwbVN4MabwgeAUmq2IkwtlMf/0NR
Yh1kA5+1i7LkCzQn+jFa/sf7smZogBEugo+zrvDfpKVknU84p6RSICTHLlwdNi1v
A11uC0Kh3X5sWSGxk6RJuQ/rYpdfeNUg9PjZkrtlQlJhtfdTMnOmPlP8EOzTdt5I
Q/vV7uc5C468z1qDVBKZ/WTpwfAXw7/P4mgkSYB4Eh99dxHp4AstCs9xSrZgmiDA
Y1gegQljDUHD9P7Fjt+8a53I37Q6x7THIzTH80XkUQH7AgMBAAE=
-----END PUBLIC KEY-----"""
ADS = ["cfbebfeb-1d45-4f53-b051-ffcff6afc72b", "4d969d92-5328-414c-93cb-e82953b0aa1e", "3839b885-784f-3abd-9d6e-9d6c966c1d45", "13bf8450-d539-318c-b6a7-4713e15e0d63", "4826bf86-ebe3-4640-93af-eb9ec86babea", "72dce20e-97e5-3820-baca-6a288d28b47e", "6e550a53-a322-3afe-9e7d-f24ba4230377", "cc69ee5b-e2eb-4ddc-9b46-ca413293ff0e", "03475a48-26c6-3ae0-ba40-0eff72710e7a", "02955fd0-a6f7-49e7-b0e2-1b8d590e525d", "20033c74-bf8c-4586-9fb6-4f936264638e", "721f78f4-e3f3-39e6-9378-ad1e6a0812b0", "808b9808-588f-4ebb-9693-8cebb325ca7f", "b0d2eba0-c443-476c-a08b-009da2068149", "8085ec1f-e1ae-4df1-8a67-83980084f955", "a811689a-eb89-4162-aeea-b98199cceb7f", "632c6e96-76df-45b8-acd5-9a1a6836f562", "69e311aa-f42b-4dad-91b4-630bfd568cc7", "6d0bf293-846d-4840-9f67-013ef2a2e0c6", "a48ba9c1-fd8c-4274-a6c3-3ab17742451a", "56b633fd-a828-48a0-86dd-a20b1aa74e2c"]
def unseal(b64, pw):
    raw = base64.b64decode(b64.strip())
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=raw[:16], iterations=100000).derive(pw.encode())
    return AESGCM(key).decrypt(raw[16:28], raw[28:], None).decode()
CID = os.environ.get('SNAP_CLIENT_ID') or '3d0daea9-147a-431e-9fe1-c687fbbe48db'
RT = os.environ.get('SNAP_REFRESH_TOKEN') or unseal(open('token.enc').read(), os.environ['DASH_KEY'])
r = json.load(urllib.request.urlopen(urllib.request.Request('https://accounts.snapchat.com/login/oauth2/access_token',
    urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': CID, 'client_secret': os.environ['SNAP_CLIENT_SECRET'], 'refresh_token': RT}).encode()), timeout=30))
def get(p): return json.load(urllib.request.urlopen(urllib.request.Request('https://adsapi.snapchat.com/v1/' + p, headers={'Authorization': 'Bearer ' + r['access_token']}), timeout=60))
out = {}
for a in ADS:
    try:
        ad = get('ads/' + a)['ads'][0]['ad']
        cr = get('creatives/' + ad['creative_id'])['creatives'][0]['creative']
        m = get('media/' + cr['top_snap_media_id'])['media'][0]['media']
        out[a] = {'ad': ad['name'], 'status': ad.get('status'), 'review': ad.get('review_status'), 'headline': cr.get('headline'), 'cta': cr.get('call_to_action'), 'creative': cr['id'], 'media': m['id'], 'media_name': m.get('name'), 'file': m.get('file_name'), 'link': m.get('download_link')}
    except urllib.error.HTTPError as e: out[a] = {'error': e.code}
    except Exception as e: out[a] = {'error': type(e).__name__}
k, iv = AESGCM.generate_key(256), os.urandom(12)
ek = serialization.load_pem_public_key(PUB).encrypt(k, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
open('media_links.enc', 'w').write(base64.b64encode(ek + iv + AESGCM(k).encrypt(iv, json.dumps(out).encode(), None)).decode())
print('ads read:', sum('error' not in v for v in out.values()), 'of', len(ADS))
