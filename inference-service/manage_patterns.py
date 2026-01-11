import numpy as np
import os
import sys

LIBRARY_PATH = "models/Two_pattern_base.npy"

def load_library():
    if not os.path.exists(LIBRARY_PATH):
        print(f"Error: {LIBRARY_PATH} not found.")
        return None
    try:
        # Load dictionary from npy file
        library = np.load(LIBRARY_PATH, allow_pickle=True).item()
        return library
    except Exception as e:
        print(f"Error loading file: {e}")
        return None

def save_library(library):
    try:
        np.save(LIBRARY_PATH, library)
        print(f"Successfully saved updated library to {LIBRARY_PATH}")
    except Exception as e:
        print(f"Error saving file: {e}")

def list_patterns():
    library = load_library()
    if library:
        print(f"\n--- Current Patterns ({len(library)}) ---")
        for name in library.keys():
            print(f" - {name}")
        print("-------------------------------")

def delete_pattern(name):
    library = load_library()
    if not library:
        return

    if name in library:
        del library[name]
        save_library(library)
        print(f"Success: Pattern '{name}' has been removed.")
    else:
        print(f"Error: Pattern '{name}' not found in library.")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python manage_patterns.py list")
        print("  python manage_patterns.py delete <pattern_name>")
        sys.exit(1)

    command = sys.argv[1]

    if command == "list":
        list_patterns()
    elif command == "delete":
        if len(sys.argv) < 3:
            print("Error: Please specify the pattern name to delete.")
        else:
            delete_pattern(sys.argv[2])
    else:
        print(f"Unknown command: {command}")
