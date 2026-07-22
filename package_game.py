"""
Erdos Invasion Packaging script.
Builds the game using Pygbag and packages it into a single shareable ZIP file
along with offline launcher scripts for Windows, macOS, and Linux.
"""
import os
import shutil
import subprocess
import zipfile
import sys

def package():
    # Make sure pygbag is installed in the venv
    venv_python = os.path.join("venv", "bin", "python")
    if not os.path.exists(venv_python):
        venv_python = sys.executable  # Fallback to current interpreter
        
    print("Step 1: Installing pygbag...")
    subprocess.run([venv_python, "-m", "pip", "install", "pygbag"])

    print("\nStep 2: Building game for WebAssembly via Pygbag...")
    subprocess.run([venv_python, "-m", "pygbag", "--build", "erdos_invasion"])
    
    web_dir = os.path.join("erdos_invasion", "build", "web")
    if not os.path.exists(web_dir):
        print("Error: Pygbag build output folder not found.")
        return

    print("\nStep 2.5: Applying automatic cache-busting patches to index.html...")
    index_path = os.path.join(web_dir, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r") as f:
            html = f.read()
        
        # Replace the fopen calls to add a time-based cache buster query parameter
        html = html.replace('platform.fopen("erdos_invasion.apk", "rb")', 
                            'platform.fopen("erdos_invasion.apk?cb=" + str(__import__("time").time()), "rb")')
        html = html.replace('platform.fopen("erdos_invasion.tar.gz", "rb")', 
                            'platform.fopen("erdos_invasion.tar.gz?cb=" + str(__import__("time").time()), "rb")')
        
        # Bypass UME (user media engagement) click block to load game instantly
        html = html.replace("while not platform.window.MM.UME:", "while False:")
        html = html.replace("ume_block : 1", "ume_block : 0")
        
        with open(index_path, "w") as f:
            f.write(html)
        print("Successfully patched index.html with automatic cache-busting and UME bypass.")
        
    print("\nStep 3: Creating offline helper scripts inside the build folder...")
    # Windows launcher
    with open(os.path.join(web_dir, "play.bat"), "w") as f:
        f.write("@echo off\n")
        f.write("echo =========================================================\n")
        f.write("echo Starting Erdos Invasion: The Ramsey Defense local server...\n")
        f.write("echo =========================================================\n")
        f.write("start http://localhost:8000\n")
        f.write("python -m http.server 8000\n")
        
    # Mac/Linux launcher
    sh_path = os.path.join(web_dir, "play.sh")
    with open(sh_path, "w") as f:
        f.write("#!/bin/bash\n")
        f.write("echo '========================================================='\n")
        f.write("echo 'Starting Erdos Invasion: The Ramsey Defense local server...'\n")
        f.write("echo '========================================================='\n")
        f.write("if [ -x \"$(command -v open)\" ]; then\n")
        f.write("  open http://localhost:8000\n")
        f.write("elif [ -x \"$(command -v xdg-open)\" ]; then\n")
        f.write("  xdg-open http://localhost:8000\n")
        f.write("fi\n")
        f.write("python3 -m http.server 8000\n")
    # Make shell script executable
    try:
        os.chmod(sh_path, 0o755)
    except Exception:
        pass
    
    # Zip the build directory
    zip_filename = "erdos_invasion_web.zip"
    print(f"\nStep 4: Packaging build into single ZIP file: {zip_filename}...")
    with zipfile.ZipFile(zip_filename, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(web_dir):
            for file in files:
                filepath = os.path.join(root, file)
                arcname = os.path.relpath(filepath, web_dir)
                zipf.write(filepath, arcname)
                
    print("\n=========================================================")
    print("Success! You can now send 'erdos_invasion_web.zip' to anyone.")
    print("To play:")
    print("1. Extract the ZIP file.")
    print("2. Double-click 'play.bat' (Windows) or run './play.sh' (Mac/Linux).")
    print("=========================================================")

if __name__ == "__main__":
    package()
