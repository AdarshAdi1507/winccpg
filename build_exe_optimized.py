"""
Optimized Build Script - Creates smaller executable
Run: python build_exe_optimized.py
"""

import subprocess
import sys
import os
import shutil

def clean_build():
    """Clean previous build artifacts"""
    dirs_to_clean = ['build', 'dist', '__pycache__']
    for dir_name in dirs_to_clean:
        if os.path.exists(dir_name):
            print(f"Cleaning {dir_name}...")
            shutil.rmtree(dir_name)
    
    # Clean pycache in subfolders
    for root, dirs, files in os.walk('.'):
        for d in dirs:
            if d == '__pycache__':
                path = os.path.join(root, d)
                print(f"Cleaning {path}...")
                shutil.rmtree(path)

def build_exe():
    """Build the optimized executable"""
    print("=" * 60)
    print("Building OPTIMIZED Executable (Smaller Size)")
    print("=" * 60)
    
    # Clean first
    clean_build()
    
    # Build command with optimizations
    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--clean',
        '--noconfirm',
        'build_exe_optimized.spec'
    ]
    
    print(f"Running: {' '.join(cmd)}")
    print("-" * 60)
    
    result = subprocess.run(cmd, cwd=os.path.dirname(os.path.abspath(__file__)) or '.')
    
    if result.returncode == 0:
        # Check file size
        exe_path = os.path.join('dist', 'OPC_UA_PostgreSQL.exe')
        if os.path.exists(exe_path):
            size_mb = os.path.getsize(exe_path) / (1024 * 1024)
            print("=" * 60)
            print(f"SUCCESS! Executable created: {exe_path}")
            print(f"Size: {size_mb:.1f} MB")
            print("=" * 60)
        else:
            print("Build completed but exe not found in expected location")
    else:
        print("Build FAILED!")
        return False
    
    return True

if __name__ == '__main__':
    success = build_exe()
    sys.exit(0 if success else 1)
