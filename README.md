# Evidence for PR "read a page as blocks and edit single blocks by id" (PRM-BDB9E6)

This branch holds the recorded run, and nothing else. It is never merged. The run used a local
stack only: page-service at pages 649dde71 (main after #510; the same tree as #510's head d8542913),
local Samantha, and the local mesh. Production and staging were not used. Workspace ids are redacted as `<ws>`,
and the API key never appears.

| File | What it shows |
|---|---|
| 00-setup.txt | HOCUSPOCUS_URL and the other env of the local page-service and Samantha, the skill's GraphQL and app URLs, and the creation of the page |
| 01-samantha-key.txt, 06-key-proof-at-head.txt | Local Samantha accepts the API key on the edit path; a wrong key is refused |
| 02-insert.txt | The demo content inserted with `insert-block` |
| 03-before.png | The page in the browser with a comment on "8 m" |
| 04-edit.txt | `blocks`, `replace-text`, then `blocks` again |
| 04-after.png | The edit ("50 kN/m") in the browser, with the comment still there |
| 05-conflict-and-commented-text.txt | A stale fingerprint gives CONFLICT, with no retry for replaceBlock; then replace-text on the commented text itself |
| 05-after-commented-text.png | "9 m" in the browser, with the comment still on it |
