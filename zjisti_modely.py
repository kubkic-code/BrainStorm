from google import genai

# Sem vlož ten svůj nový API klíč (nech ho v uvozovkách)
KLIC = "tvůj_api_klíč_zde"

client = genai.Client(api_key=KLIC)

print("Hledám všechny dostupné modely pro tvůj klíč...\n")

# Jednoduše vypíšeme úplně všechno, co Google vrátí
for model in client.models.list():
    print(model.name)