"""BrainStorm CLI — vstupní bod.

Spuštění:
    py run.py init              Inicializace vaultu
    py run.py learn "cíl"       Nový učební cyklus
    py run.py status            Přehled progressu
"""
from src.main import app

if __name__ == "__main__":
    app()
