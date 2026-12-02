# Keeps Render Free alive - tiny web server
from flask import Flask
import threading
app = Flask(__name__)
@app.route("/")
def home(): return "Rosearch Bot is ONLINE ✅ - /rs works!"
def run(): app.run(host="0.0.0.0", port=10000)
def keep_alive(): threading.Thread(target=run, daemon=True).start()
