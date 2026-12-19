Third-Party Notices and Licenses
================================

ModelBridge (version 0.6.0) is distributed under the Apache License, Version 2.0
(see LICENSE). This document lists the third-party software bundled or
transitively distributed with ModelBridge, together with their license
obligations and attribution requirements.

This is a good-faith inventory based on declared dependencies in pyproject.toml
and pinned versions in requirements.lock. It is not legal advice. Verify exact
license texts against the upstream packages before redistribution.

Core Dependencies (always installed)
-------------------------------------

| Package | Pinned version | License (declared upstream) | Attribution required |
| --- | --- | --- | --- |
| httpx | 0.28.1 | BSD-3-Clause | Yes |
| json5 | 0.17.3 | BSD-3-Clause | Yes |
| keyring | 25.7.0 | MIT / PSF | Yes |
| pydantic | 2.14.1 | MIT | Yes |
| platformdirs | 4.13.3 | MIT | Yes |
| rich | 15.0.0 | MIT | Yes |
| typer | 0.27.3 | MIT | Yes |

Optional Dependencies (crypto extra)
-------------------------------------

| Package | Version constraint | License (declared upstream) | Attribution required |
| --- | --- | --- | --- |
| cryptography | >=41 | BSD-3-Clause / Apache-2.0 | Yes |
| argon2-cffi | >=23 | MIT / Apache-2.0 | Yes |

Optional Dependencies (marketplace extra)
-----------------------------------------

| Package | Version constraint | License (declared upstream) | Attribution required |
| --- | --- | --- | --- |
| fastapi | >=0.100 | MIT | Yes |
| uvicorn[standard] | >=0.27 | BSD-3-Clause | Yes |
| python-stripe | >=8.5 | MIT | Yes |
| pyjwt[crypto] | >=2.8 | MIT | Yes |

Development Dependencies
------------------------

| Package | Version constraint | License (declared upstream) | Attribution required |
| --- | --- | --- | --- |
| bandit | >=1.7 | Apache-2.0 | Yes |
| mypy | >=1.10 | MIT | Yes |
| pip-audit | >=2.7 | Apache-2.0 | Yes |
| pytest | >=8.2 | MIT | Yes |
| pytest-cov | >=5.0 | BSD-3-Clause | Yes |
| ruff | >=0.6 | MIT / MPL-2.0 | Yes |

Transitive Dependencies
-----------------------

requirements.lock pins the full transitive closure (69 packages). Notable
transitive packages with copyleft or attribution obligations include anyio,
certifi, httpcore, urllib3, packaging, pluggy, and others — each under
permissive licenses (MIT, BSD, Apache-2.0, ISC, or Python Software Foundation
license). No GPL, AGPL, or LGPL dependencies were identified in the pinned
lockfile.

License Obligations Summary
---------------------------

- All listed licenses are permissive (MIT, BSD-3-Clause, Apache-2.0, PSF).
- No copyleft (GPL/AGPL/LGPL) dependencies identified.
- Attribution: reproduce each license's copyright notice and disclaimer when
  redistributing ModelBridge. This document satisfies that requirement for the
  listed packages.
- Source availability: corresponding source for each package is available from
  the Python Package Index (PyPI) at https://pypi.org/project/<package>/.

Notice
------

This document does not constitute a license grant. The Apache-2.0 license for
ModelBridge itself (see LICENSE) governs use of ModelBridge. Third-party
components remain subject to their own respective licenses.

Generated: 2026-12-03
Version: 0.6.0