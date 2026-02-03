"""
Quick OPC UA Connection Test
Tests if the OPC UA server is reachable
"""

import socket
import asyncio
from asyncua import Client
import sys

# Server details from config.py
OPCUA_URL = "opc.tcp://192.168.1.90:4862"
HOST = "192.168.1.90"
PORT = 4862

def test_ping():
    """Test if server is pingable"""
    print("\n" + "="*60)
    print("TEST 1: Ping Server".center(60))
    print("="*60)
    
    import subprocess
    try:
        result = subprocess.run(
            ['ping', '-n', '2', HOST],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            print(f"✅ Server {HOST} is REACHABLE")
            print(result.stdout)
            return True
        else:
            print(f"❌ Server {HOST} is NOT REACHABLE")
            print(result.stdout)
            return False
    except Exception as e:
        print(f"❌ Ping failed: {e}")
        return False

def test_tcp_port():
    """Test if TCP port is open"""
    print("\n" + "="*60)
    print(f"TEST 2: TCP Port {PORT}".center(60))
    print("="*60)
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    
    try:
        result = sock.connect_ex((HOST, PORT))
        if result == 0:
            print(f"✅ Port {PORT} is OPEN")
            sock.close()
            return True
        else:
            print(f"❌ Port {PORT} is CLOSED (Error code: {result})")
            print("\nPossible reasons:")
            print("  1. OPC UA server is not running")
            print("  2. Firewall is blocking the port")
            print("  3. Server is listening on different port")
            sock.close()
            return False
    except socket.timeout:
        print(f"❌ Connection TIMEOUT")
        print("  Server is not responding")
        sock.close()
        return False
    except Exception as e:
        print(f"❌ TCP test failed: {e}")
        sock.close()
        return False

async def test_opcua_connect():
    """Test OPC UA connection"""
    print("\n" + "="*60)
    print("TEST 3: OPC UA Connection".center(60))
    print("="*60)
    
    print(f"Connecting to: {OPCUA_URL}")
    print("Please wait (timeout: 20 seconds)...")
    
    client = Client(OPCUA_URL)
    client.session_timeout = 20000  # 20 second timeout
    
    try:
        await asyncio.wait_for(client.connect(), timeout=20.0)
        print("✅ OPC UA connection SUCCESSFUL")
        
        # Try to read something
        try:
            root = client.get_root_node()
            print(f"✅ Root node accessible: {await root.read_browse_name()}")
        except Exception as e:
            print(f"⚠️ Connected but can't read root: {e}")
        
        await client.disconnect()
        return True
        
    except asyncio.TimeoutError:
        print("❌ OPC UA connection TIMEOUT")
        print("\nPossible reasons:")
        print("  1. Server requires authentication (username/password)")
        print("  2. Server is running but not accepting connections")
        print("  3. Security policy mismatch")
        print("  4. Network latency issues")
        return False
        
    except Exception as e:
        print(f"❌ OPC UA connection FAILED: {e}")
        print(f"   Error type: {type(e).__name__}")
        return False

async def main():
    print("\n" + "="*60)
    print("OPC UA Connection Diagnostics".center(60))
    print("="*60)
    print(f"Target: {OPCUA_URL}")
    print("="*60)
    
    # Run tests
    results = {}
    
    results['ping'] = test_ping()
    results['tcp'] = test_tcp_port()
    results['opcua'] = await test_opcua_connect()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY".center(60))
    print("="*60)
    
    for test, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{test.upper():<15} {status}")
    
    print("="*60)
    
    if all(results.values()):
        print("\n✅ ALL TESTS PASSED - Server is working correctly!")
    elif results['ping'] and results['tcp']:
        print("\n⚠️ Network is OK, but OPC UA connection failed")
        print("   → Check server authentication settings")
        print("   → Check server security policy")
    elif results['ping']:
        print("\n⚠️ Server is reachable, but port is closed")
        print("   → Check if OPC UA server is running")
        print("   → Check firewall settings")
    else:
        print("\n❌ Server is not reachable")
        print("   → Check IP address: " + HOST)
        print("   → Check network connection")
        print("   → Check if server is turned on")
    
    print("\n")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n👋 Test interrupted by user")
    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        sys.exit(1)
