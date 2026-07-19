import os
from dotenv import load_dotenv
from google import genai

load_dotenv()
KLIC = os.getenv("GEMINI_API_KEY")

if not KLIC:
    print("CHYBA: GEMINI_API_KEY nebyl nalezen v .env")
    exit(1)

client = genai.Client(api_key=KLIC)

print("Hledám všechny dostupné modely pro tvůj klíč...\n")

for model in client.models.list():
    if "flash" in model.name.lower():
        print(f"Nalezen Flash model: {model.name}")