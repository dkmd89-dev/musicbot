import json
import shutil
from pathlib import Path

history_file = Path("/mnt/128ssd/musicbot/history/user_histories/play_history_dkmd.json")
state_file = Path("/mnt/128ssd/musicbot/history/play_count_states/play_count_state_dkmd.json")

# 1. Backup erstellen
for f in (history_file, state_file):
    if f.exists():
        shutil.copy2(f, f.with_suffix(".json.bak"))
        print(f"📦 Backup erstellt: {f.name}.bak")

def contains_upper_makko(obj):
    """Prüft rekursiv (case-sensitive) auf 'Makko' mit großem M."""
    if isinstance(obj, str):
        return "Makko" in obj
    elif isinstance(obj, dict):
        return any(contains_upper_makko(k) or contains_upper_makko(v) for k, v in obj.items())
    elif isinstance(obj, list):
        return any(contains_upper_makko(item) for item in obj)
    return False

def is_record_dict(d):
    """Erkennt, ob ein Dict ein einzelner Track-/Play-Datensatz ist."""
    record_hints = ("artist", "artists", "title", "track", "song", "uri", "url", "interpret", "titel", "name")
    return any(any(hint in str(k).lower() for hint in record_hints) for k in d.keys())

def clean(obj, in_list=False):
    if isinstance(obj, list):
        new_list = []
        for item in obj:
            if isinstance(item, (str, int, float)):
                if "Makko" not in str(item):
                    new_list.append(item)
            elif isinstance(item, dict):
                # In einer Liste ist jedes Dict ein einzelner Eintrag/Play
                if not contains_upper_makko(item):
                    new_list.append(clean(item, in_list=True))
            elif isinstance(item, list):
                cleaned = clean(item, in_list=True)
                if cleaned:
                    new_list.append(cleaned)
        return new_list

    elif isinstance(obj, dict):
        # Falls das Dict selbst ein einzelner Record ist und in einer Liste/im Wert steckt
        if in_list and contains_upper_makko(obj):
            return None

        new_dict = {}
        for k, v in obj.items():
            # Key enthält 'Makko' -> Paar komplett entfernen
            if "Makko" in str(k):
                continue

            if isinstance(v, dict):
                # Wenn Value ein einzelner Record ist und 'Makko' enthält -> Key entfernen
                if is_record_dict(v) and contains_upper_makko(v):
                    continue
                cleaned_v = clean(v)
                new_dict[k] = cleaned_v

            elif isinstance(v, list):
                cleaned_v = clean(v, in_list=True)
                new_dict[k] = cleaned_v

            else:
                # Scalar (String, Zahl, Bool) -> nur behalten, wenn kein 'Makko' enthalten
                if "Makko" not in str(v):
                    new_dict[k] = v
        return new_dict

    return obj

for file_path in (history_file, state_file):
    if not file_path.exists():
        print(f"❌ Datei nicht gefunden: {file_path}")
        continue

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    cleaned = clean(data)

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2, ensure_ascii=False)

    print(f"✅ Bereinigt: {file_path.name} (nur 'Makko' mit großem M entfernt, 'makko' behalten)")

print("🎉 Fertig!")
