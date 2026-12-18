from modelbridge.api.server import Scope
from modelbridge.security import SecurityContext


# Mock principal for testing
class MockPrincipal:
    def __init__(self, scopes):
        self.scopes = scopes


# Mock adapter class
class MockAdapter:
    def invoke(self, capability, input_data):
        return {"status": "success", "capability": capability, "input": input_data}


# Test generic read permissions
def test_generic_read_permissions():
    # Create a mock principal with read permission
    principal = MockPrincipal({Scope.READ})
    _ = SecurityContext(principal)

    # Test that read permissions are granted
    adapter = MockAdapter()  # Mock adapter
    capability = "generic.read"
    required_scopes = {Scope.READ}

    # This should pass
    SecurityContext._check_connector_permission(adapter, capability, required_scopes, principal)
    print("Generic read permissions test passed")


# Test generic write permissions
def test_generic_write_permissions():
    # Create a mock principal with write permission
    principal = MockPrincipal({Scope.WRITE})
    _ = SecurityContext(principal)

    # Test that write permissions are granted
    adapter = MockAdapter()  # Mock adapter
    capability = "generic.write"
    required_scopes = {Scope.WRITE}

    # This should pass
    SecurityContext._check_connector_permission(adapter, capability, required_scopes, principal)
    print("Generic write permissions test passed")


# Test generic read permissions denial
def test_generic_read_denial():
    # Create a mock principal without read permission
    principal = MockPrincipal({Scope.WRITE})  # No read permission
    _ = SecurityContext(principal)

    # Test that read permissions are denied
    adapter = MockAdapter()  # Mock adapter
    capability = "generic.read"
    required_scopes = {Scope.READ}

    # This should raise an exception
    try:
        SecurityContext._check_connector_permission(adapter, capability, required_scopes, principal)
        print("ERROR: Read permission should have been denied!")
    except PermissionError:
        print("Generic read permissions denial test passed")
    except Exception as e:
        print(f"Unexpected error: {e}")


# Run the tests
if __name__ == "__main__":
    test_generic_read_permissions()
    test_generic_write_permissions()
    test_generic_read_denial()
    print("All generic connector authorization tests completed")
