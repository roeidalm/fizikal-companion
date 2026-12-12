# Third-party notices

The application core, web frontend, Home Assistant integration, dashboard
examples and regression tests are ported, at the repository owner's request,
from [Arbox Companion](https://github.com/roeidalm/arbox-companion), revision
`cdde74e5c6c9867f750c995a72935e0341fe2c12`.
`research/port-manifest.json` records original file hashes and the initial
mechanical transformation. The Arbox HTTP transport, credentials, account
state, captures and deployment configuration were excluded. Legacy core DTO
names and comments do not establish facts about Fizikal's API.

The abstract mountain/checkmark brand assets come from that source. Exact
reviewed file hashes are recorded in `research/reviewed-brand-assets.json`.
They contain no people, credentials or account data.

The metadata in `fizikal-server/app/exercises_catalog.json` derives from
[hasaneyldrm/exercises-dataset](https://github.com/hasaneyldrm/exercises-dataset),
revision `7455efae41b330c265e7cd4b78dfa848e7ce5ebd`.
Copyright (c) 2026 Hasan Emir Yıldırım. The metadata and dataset structure are
used under the MIT license. Its full license and media exception are retained
in `licenses/exercises-dataset.txt`. Separately licensed Gym visual images
and animations are not included.

Dependencies are installed as packages and retain their original licenses.
Fizikal, Holmes Place and Country HaAliyah name third-party services. This is
an independent companion, not their official application.

The optional local REA/DAE tools, installed app packages and raw reverse
engineering artifacts are not distributed.
