---
| Use when implementing centralized connector authorization that enforces capability-specific permissions.
| <behavior>Enforce connector capability permissions before execution, using declared scopes instead of generic API permissions.
| <version>1.0</version>
| <created>2026-12-15</created>
| <author>Arega</author>
| <description>Implement centralized capability authorization by modifying execute_capability to check capability-specific permissions:
\n\n1. Resolve the requested capability to get the actual capability object\n2. Extract the capability's declared scopes from capability.scopes\n3. Create authorization request with capability-specific scopes\n4. Check authorization with those specific permissions\n\nThis ensures connector-specific permission enforcement without hardcoding GitHub permissions.
---