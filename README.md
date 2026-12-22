# Render par deploy
1. Ye files ek private GitHub repo me upload karein.
2. Render > New > Web Service > repo chunein.
3. Build command: pip install -r requirements.txt
4. Start command: gunicorn app:app --bind 0.0.0.0:$PORT --threads 4
5. Environment variables: MONGO_URI (Atlas), SECRET_KEY (lamba random text), ADMIN_PASSWORD (strong), API_KEY (lamba random text)
6. https://<aapka-app>.onrender.com/admin kholein, account save karein, ₹1 ka link banakar test karein.

# Bot se jodna
POST /api/create-order, header X-API-Key, JSON {"amount": 49, "note": "telegram user id"} -> pay_url milega.
GET /api/order/<order_id> -> status "PAID" aane par premium chalu karein. Ek order par ek hi baar.
Bot ko ye check khud karte rehna hai (har 10 second), customer page band kar sakta hai.
