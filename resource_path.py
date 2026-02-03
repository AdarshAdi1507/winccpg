"""
Resource path helper for PyInstaller bundled applications.

When running as a PyInstaller .exe, bundled data files are extracted to a
temporary directory. This module provides a helper function to get the
correct path to these resources whether running as a script or as an exe.
"""

import os
import sys


def get_resource_path(relative_path):
    """
    Get the absolute path to a resource file.
    
    Works both when running as a Python script and when bundled as a PyInstaller exe.
    
    Args:
        relative_path: Path relative to the application root (e.g., 'oee_availability/oee_config.json')
    
    Returns:
        Absolute path to the resource file
    """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        # When running as bundled exe, _MEIPASS contains the path to extracted files
        base_path = sys._MEIPASS
    except AttributeError:
        # Not running as bundled exe, use the normal path
        # Get the directory where this script is located
        base_path = os.path.dirname(os.path.abspath(__file__))
        # Go up one level if we're in a subdirectory
        if os.path.basename(base_path) in ['oee_availability', 'fault_monitor', 'ui', 'opcua']:
            base_path = os.path.dirname(base_path)
    
    return os.path.join(base_path, relative_path)


def get_module_resource_path(module_file, filename):
    """
    Get the path to a resource file in the same directory as a module.
    
    This function handles both normal Python execution and PyInstaller bundled execution.
    
    Args:
        module_file: The __file__ attribute of the calling module (e.g., __file__)
        filename: The filename of the resource (e.g., 'oee_config.json')
    
    Returns:
        Absolute path to the resource file
    
    Example usage in a module:
        from resource_path import get_module_resource_path
        config_path = get_module_resource_path(__file__, 'oee_config.json')
    """
    try:
        # PyInstaller bundled exe
        base_path = sys._MEIPASS
        # Get the relative directory from the module's original location
        # e.g., if module_file was 'oee_availability/oee_handler.py', 
        # we want 'oee_availability'
        module_dir = os.path.dirname(module_file)
        dir_name = os.path.basename(module_dir)
        
        # For bundled exe, resources are in the root or in their original subdirectories
        resource_path = os.path.join(base_path, dir_name, filename)
        if os.path.exists(resource_path):
            return resource_path
        
        # Try without subdirectory (flat structure)
        resource_path = os.path.join(base_path, filename)
        if os.path.exists(resource_path):
            return resource_path
        
        # Fall back to original path
        return os.path.join(os.path.dirname(module_file), filename)
        
    except AttributeError:
        # Not bundled, use normal path relative to the module
        return os.path.join(os.path.dirname(module_file), filename)


def is_bundled():
    """
    Check if the application is running as a PyInstaller bundle.
    
    Returns:
        True if running as bundled exe, False if running as script
    """
    return hasattr(sys, '_MEIPASS')


def get_base_path():
    """
    Get the base path for the application.
    
    Returns:
        The temp extraction directory if bundled, or the script directory if not
    """
    try:
        return sys._MEIPASS
    except AttributeError:
        return os.path.dirname(os.path.abspath(__file__))
