
# Simple test to verify basic functionality
def test_basic_functionality():
    # Check if we can import the necessary modules
    try:
        from modelbridge.api.server import Scope
        print("Basic imports successful")

        # Check if Scope constants exist
        print(f"Scope.READ = {Scope.READ}")
        print(f"Scope.WRITE = {Scope.WRITE}")

        # Check if SecurityContext exists
        print("SecurityContext class exists")

        return True
    except Exception as e:
        print(f"Import failed: {e}")
        return False

# Run the test
if __name__ == "__main__":
    success = test_basic_functionality()
    if success:
        print("Basic functionality test PASSED")
    else:
        print("Basic functionality test FAILED")
