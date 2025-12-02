#!/usr/bin/env python
"""Test script for vetric app"""
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from vetric.app import App

if __name__ == "__main__":
    print("Starting vetric app test...")
    
    try:
        app = App()
        
        # Test with 10 records
        print("\nFetching and processing queued records...")
        result = app.run(limit=10)
        
        print("\n" + "="*50)
        print("Processing Summary:")
        print("="*50)
        print(f"Success: {result.get('success')}")
        print(f"Processed: {result.get('processed', 0)}")
        print(f"Completed: {result.get('completed', 0)}")
        print(f"Failed: {result.get('failed', 0)}")
        
        if result.get('error'):
            print(f"Error: {result.get('error')}")
        
        if result.get('results'):
            print("\nResults:")
            for r in result.get('results', []):
                status = "[OK]" if r.get('success') else "[FAIL]"
                status_code = r.get('status_code', 'N/A')
                error = r.get('error', 'Success')
                print(f"  {status} {r.get('slug', 'unknown')} (status_code: {status_code}): {error}")
        
        if result.get('saved_files'):
            print("\nSaved Files:")
            for filepath in result.get('saved_files', []):
                print(f"  - {filepath}")
        
        print("\n" + "="*50)
    except Exception as e:
        print(f"\nError running app: {str(e)}")
        import traceback
        traceback.print_exc()

