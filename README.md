# 🧠 BrainStorm — Osobní AI Mentor & Druhý Mozek

Osobní AI mentor a interaktivní "druhý mozek" pro hluboké učení. Postavený na **Gemini API**, **Obsidianu** a **Pythonu**.

Systém tě provede strukturovaným učením jakéhokoli tématu — od nastavení cíle, přes vytvoření roadmapy, až po kvízy a propojování znalostí.

---

## 🚀 Rychlý start

### 1. Nainstaluj závislosti
```bash
py -m pip install -r requirements.txt
```

### 2. Nastav API klíč
Otevři soubor `.env` a vlož svůj Gemini API klíč:
```
GEMINI_API_KEY=tvůj_skutečný_api_klíč
```

### 3. Inicializuj vault
```bash
py run.py init
```

### 4. Otevři vault v Obsidianu
Otevři složku `vault/` jako nový vault v Obsidianu.

**Doporučené pluginy:**
- **Dataview** — dynamické dotazy nad poznámkami (frontmatter)
- **Templater** — pokročilé šablony a automatizace

### 5. Začni se učit!
```bash
py run.py learn "Chci znát 70% základů filozofie pro debaty"
```
Agent-plánovač se tě zeptá na pár upřesňujících otázek (např. kolik máš času, jaký jsi level). Až budeš s navrženým plánem spokojený, stačí napsat **"hotovo"**, **"schvaluji"** nebo **"vygeneruj"** (nebo cokoliv podobného) a systém vytvoří kompletní strukturu tvého nového předmětu v Obsidianu!

---

## 📋 CLI příkazy

| Příkaz | Popis |
|--------|-------|
| `py run.py init` | 🏗️ Inicializace vault struktury |
| `py run.py learn "cíl"` | 📚 Spuštění nového učebního cyklu |
| `py run.py status` | 📊 Přehled progressu |

---

## 🏗️ Architektura

```
Python CLI → Orchestrátor → AI Agenti (Gemini API)
                          → File Manager → Obsidian Vault (.md soubory)
                          → RAG Engine → ChromaDB (plánováno)
```

### AI Agenti
- 🗺️ **Plánovač** — generuje roadmapy a úkoly
- 📚 **Učitel** — výklad látky, Feynmanova technika (plánováno)
- 🎯 **Examinátor** — kvízy a gatekeeping (plánováno)
- ⚔️ **Oponent** — debaty a argumentace (plánováno)

---

## 📁 Struktura projektu

```
BrainStorm/
├── .env                    # API klíč
├── run.py                  # CLI vstupní bod
├── requirements.txt        # Závislosti
├── src/                    # Zdrojový kód
│   ├── main.py             # CLI příkazy
│   ├── config.py           # Konfigurace
│   ├── agents/             # AI agenti
│   ├── core/               # Jádro systému
│   └── vault/              # Správa Obsidian vaultu
├── vault/                  # Obsidian Vault (data)
│   ├── 00_Inbox/
│   ├── 01_Roadmaps/
│   ├── 02_Knowledge/
│   ├── 03_Reviews/
│   ├── 04_Debates/
│   └── _system/            # Systémové JSON soubory
└── materials/              # Studijní materiály (pro RAG)
```

---

## ⚙️ Tech Stack

- **Python 3.14+**
- **Gemini 2.5 Flash** — AI mozek
- **Typer + Rich** — CLI framework
- **Obsidian** — Frontend & znalostní databáze
- **ChromaDB** — Vektorová DB pro RAG (plánováno)
