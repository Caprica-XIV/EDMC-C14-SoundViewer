import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Dépôt voisin du serveur (tests d'intégration du worker), s'il est présent.
SERVER_REPO = ROOT.parent / "C14-webservice"
if SERVER_REPO.is_dir():
    sys.path.insert(0, str(SERVER_REPO))
