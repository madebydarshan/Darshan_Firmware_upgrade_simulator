from flask import Flask, render_template
import shutil
import os
import json
import time
import ctypes
import sys

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except:
        return False

def init_fs():
    """Ensure directory structure exists before the app starts."""
    folders = ["SlotA", "SlotB", "Metadata", "UpgradePackage"]
    for folder in folders:
        path = os.path.join(BASE_DIR, folder)
        if not os.path.exists(path):
            os.makedirs(path)
            print(f"Created directory: {folder}")
    
    meta_path = os.path.join(BASE_DIR, "Metadata", "boot.json")
    if not os.path.exists(meta_path):
        with open(meta_path, "w") as f:
            json.dump({"active_slot": "A"}, f, indent=4)
            
    check_path = os.path.join(BASE_DIR, "Metadata", "can_check.txt")
    if not os.path.exists(check_path):
        with open(check_path, "w") as f:
            f.write("pass")

def get_meta_path():
    return os.path.join(BASE_DIR, "Metadata", "boot.json")

def load_metadata():
    with open(get_meta_path(), "r") as f:
        return json.load(f)

def save_metadata(data):
    """Atomically update metadata to prevent corruption."""
    path = get_meta_path()
    temp_path = path + ".tmp"
    with open(temp_path, "w") as f:
        json.dump(data, f, indent=4)
    os.replace(temp_path, path)

def force_remove_link(path):
    """Robustly remove a file, symlink, or directory."""
    if os.path.lexists(path):
        try:
            if os.path.islink(path):
                os.unlink(path)
            elif os.path.isfile(path):
                os.remove(path)
            else:
                shutil.rmtree(path)
        except Exception as e:
            print(f"Cleanup warning: {e}")

@app.route("/")
def home():
    return render_template("index.html")

def check_health():
    """Reads the can_check.txt file to simulate a system health check."""
    check_path = os.path.join(BASE_DIR, "Metadata", "can_check.txt")
    try:
        with open(check_path, "r") as f:
            return f.read().strip().lower() != "fail"
    except:
        return True

@app.route("/upgrade")
def upgrade():
    meta = load_metadata()
    active = meta["active_slot"]

    if active == "A":
        target = "B"
    else:
        target = "A"

    try:
        # --- Phase 1: Pre-Downtime (Preparation) ---
        shutil.copy(os.path.join(BASE_DIR, "UpgradePackage", "firmware.py"), 
                    os.path.join(BASE_DIR, f"Slot{target}", "firmware.py"))
        shutil.copy(os.path.join(BASE_DIR, "UpgradePackage", "version.txt"), 
                    os.path.join(BASE_DIR, f"Slot{target}", "version.txt"))
        time.sleep(2) 

        # --- Phase 2: Downtime (The Switch) ---
        active_link = os.path.join(BASE_DIR, "Active")
        force_remove_link(active_link)
        
        time.sleep(1)
        # Create symlink using native python (requires Admin)
        os.symlink(os.path.join(BASE_DIR, f"Slot{target}"), active_link, target_is_directory=True)

        # --- Phase 3: Post-Downtime (Verification) ---
        time.sleep(1) 
        if not check_health():
            print("Health check FAILED. Initiating rollback...")
            if rollback(active):
                # Explicitly sync metadata after a successful rollback
                meta["active_slot"] = active
                save_metadata(meta)
                return {"status": "error", "message": "Post-Downtime Verification Failed. Rolled back to Slot " + active}
            else:
                print("Rollback CRASHED.")
                return {"status": "error", "message": "Verification failed and Rollback crashed."}

        # Commit the upgrade
        meta["active_slot"] = target
        save_metadata(meta)

        return {"status": "success", "message": f"Upgrade Success! Now running on Slot {target}"}
        
    except Exception as e:
        print(f"Orchestration Error: {str(e)}")
        return {"status": "error", "message": f"System Error: {str(e)}"}

def rollback(slot):
    try:
        active_link = os.path.join(BASE_DIR, "Active")
        force_remove_link(active_link)
        os.symlink(os.path.join(BASE_DIR, f"Slot{slot}"), active_link, target_is_directory=True)
        return True
    except:
        return False

if __name__ == "__main__":
    if not is_admin():
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        print("ERROR: This script MUST be run as ADMINISTRATOR.")
        print("The 'mklink' command requires elevated privileges.")
        print("Please restart your terminal as Administrator.")
        print("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")
        sys.exit(1)

    init_fs()
    app.run(host='127.0.0.1', port=5001, debug=True, use_reloader=False)