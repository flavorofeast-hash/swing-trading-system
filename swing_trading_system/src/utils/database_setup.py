import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.utils.database_models import init_database
from config.settings import DB_DIR

def setup_database():
    print("Setting up database...")
    print(f"Directory: {DB_DIR}")
    engine = init_database()
    print("Database initialized!")
    print("Tables created successfully.")

if __name__ == "__main__":
    setup_database()
