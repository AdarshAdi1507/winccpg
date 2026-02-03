"""
Network connectivity testing script
Run this on Machine B to verify all connections before running the main application
"""

import socket
import asyncio
import psycopg2
from asyncua import Client
import sys

# Colors for terminal output
class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    RESET = '\033[0m'

def print_header(text):
    print(f"\n{Colors.BLUE}{'='*60}{Colors.RESET}")
    print(f"{Colors.BLUE}{text.center(60)}{Colors.RESET}")
    print(f"{Colors.BLUE}{'='*60}{Colors.RESET}\n")

def print_success(text):
    print(f"{Colors.GREEN}✓ {text}{Colors.RESET}")

def print_error(text):
    print(f"{Colors.RED}✗ {text}{Colors.RESET}")

def print_info(text):
    print(f"{Colors.YELLOW}ℹ {text}{Colors.RESET}")

# Test 1: Ping Machine A
def test_ping(host):
    print_header("TEST 1: Ping Machine A")
    print_info(f"Pinging {host}...")
    
    import subprocess
    try:
        result = subprocess.run(
            ['ping', '-n', '2', host],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            print_success(f"Machine A ({host}) is reachable")
            return True
        else:
            print_error(f"Machine A ({host}) is NOT reachable")
            return False
    except Exception as e:
        print_error(f"Ping test failed: {e}")
        return False

# Test 2: TCP Port connectivity
def test_tcp_port(host, port):
    print_header(f"TEST 2: TCP Connection to OPC UA Server")
    print_info(f"Testing TCP connection to {host}:{port}...")
    
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(5)
    
    try:
        result = sock.connect_ex((host, port))
        if result == 0:
            print_success(f"Port {port} on {host} is OPEN and accepting connections")
            sock.close()
            return True
        else:
            print_error(f"Port {port} on {host} is CLOSED or unreachable")
            print_info("Possible issues:")
            print_info("  - Firewall blocking the port")
            print_info("  - OPC UA server not running")
            print_info("  - Wrong IP/Port configuration")
            sock.close()
            return False
    except socket.timeout:
        print_error(f"Connection to {host}:{port} timed out")
        sock.close()
        return False
    except Exception as e:
        print_error(f"TCP test failed: {e}")
        sock.close()
        return False

# Test 3: PostgreSQL Connection
def test_postgresql(host, port, user, password, database):
    print_header("TEST 3: PostgreSQL Connection")
    print_info(f"Testing PostgreSQL connection to {host}:{port}...")
    
    try:
        conn = psycopg2.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            connect_timeout=5
        )
        print_success(f"PostgreSQL connection successful")
        
        cur = conn.cursor()
        cur.execute("SELECT version();")
        version = cur.fetchone()[0]
        print_info(f"PostgreSQL Version: {version}")
        
        cur.close()
        conn.close()
        return True
        
    except psycopg2.OperationalError as e:
        print_error(f"PostgreSQL connection failed: {e}")
        print_info("Possible issues:")
        print_info("  - PostgreSQL service not running")
        print_info("  - Wrong credentials")
        print_info("  - Database doesn't exist (this is OK, it will be created)")
        return False
    except Exception as e:
        print_error(f"PostgreSQL test failed: {e}")
        return False

# Test 4: OPC UA Connection
async def test_opcua(url):
    print_header("TEST 4: OPC UA Server Connection")
    print_info(f"Testing OPC UA connection to {url}...")
    
    client = Client(url, timeout=10)
    
    try:
        await client.connect()
        print_success("OPC UA connection successful")
        
        # Get server info
        server_info = await client.get_server_node().read_browse_name()
        print_info(f"Connected to: {server_info}")
        
        # Try to read root node
        root = client.get_root_node()
        children = await root.get_children()
        print_info(f"Root node has {len(children)} child nodes")
        
        await client.disconnect()
        return True
        
    except Exception as e:
        print_error(f"OPC UA connection failed: {e}")
        print_info("Possible issues:")
        print_info("  - OPC UA server not running")
        print_info("  - Authentication required")
        print_info("  - Wrong endpoint URL")
        print_info("  - Firewall blocking connection")
        try:
            await client.disconnect()
        except:
            pass
        return False

# Main test runner
async def run_all_tests():
    print_header("NETWORK CONNECTIVITY TEST SUITE")
    print_info("Machine B (This machine): 192.168.5.52")
    print_info("Machine A (WinCC/OPC UA): 192.168.5.11")
    print_info("OPC UA Endpoint: opc.tcp://10.5.0.146:4862")
    
    results = {}
    
    # Test 1: Ping
    results['ping'] = test_ping('192.168.5.11')
    
    # Test 2: TCP Port
    results['tcp'] = test_tcp_port('10.5.0.146', 4862)
    
    # Test 3: PostgreSQL
    results['postgresql'] = test_postgresql(
        'localhost',
        5432,
        'postgres',
        'postgre123',
        'postgres'  # Connect to default postgres database
    )
    
    # Test 4: OPC UA
    results['opcua'] = await test_opcua('opc.tcp://10.5.0.146:4862')
    
    # Summary
    print_header("TEST SUMMARY")
    
    total = len(results)
    passed = sum(results.values())
    
    for test_name, passed_test in results.items():
        status = "PASSED" if passed_test else "FAILED"
        color = Colors.GREEN if passed_test else Colors.RED
        print(f"{color}{test_name.upper()}: {status}{Colors.RESET}")
    
    print(f"\n{Colors.BLUE}Total: {passed}/{total} tests passed{Colors.RESET}\n")
    
    if passed == total:
        print_success("All tests passed! You can run the main application.")
        return True
    else:
        print_error("Some tests failed. Please fix the issues before running the main application.")
        return False

if __name__ == "__main__":
    try:
        result = asyncio.run(run_all_tests())
        sys.exit(0 if result else 1)
    except KeyboardInterrupt:
        print("\n\nTest interrupted by user")
        sys.exit(1)
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        sys.exit(1)
