def test_invoke_connector_structure():
    # This is a basic verification that the method structure is correct
    # We're not actually testing the security logic, just the structure

    # Check that the method exists and has the right signature
    import inspect

    from modelbridge.api.server import ModelBridge

    # Get the method signature
    sig = inspect.signature(ModelBridge.invoke_connector)
    print(f"Method signature: {sig}")

    # Check that it has the expected parameters
    params = list(sig.parameters.keys())

    if "connector_id" in params and "data" in params:
        print("Method signature is correct")
        return True
    else:
        print(f"Method signature is incorrect. Expected: ['connector_id', 'data'], Got: {params}")
        return False


# Run the test
if __name__ == "__main__":
    success = test_invoke_connector_structure()
    if success:
        print("Structure verification PASSED")
    else:
        print("Structure verification FAILED")
