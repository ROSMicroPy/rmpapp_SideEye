# Upstream source

Retrieved 2026-11-10 from STMicroelectronics/fp-sns-datalog2,
`Drivers/BSP/Components/vl53l9`, core 1.0.0, patch 0.17:
https://github.com/STMicroelectronics/fp-sns-datalog2/tree/main/Drivers/BSP/Components/vl53l9

Git blob SHA-1 identities from GitHub's contents API (immutable source identities):

| File | Blob SHA-1 |
| --- | --- |
| vl53l9.c | 8d97e9974be4928b1b014e9f9eb36bdf0828e425 |
| vl53l9.h | 85e35bdb23a312ae72035fb1fbb4c523dd8cfa20 |
| vl53l9_reg.h | 833a5caa3a713c304addca97be5897c1f6080915 |
| vl53l9_platform.h | 44bcd67780da178038726d93b035358a633f2e19 |
| vl53l9_patch.h | 0b7a3b5dd06e4cff86d67ab0830d43f42f9a0649 |
| LICENSE.md | 4a464d09d06f544e62ce5d0538e9eb1c5cebab92 |

Source code is unchanged; retrieval may normalize trailing newlines. The host
adapter is the adjacent `../vl53l9_bridge.c`, not part of the upstream component.
The firmware asset comes directly from `g_vl53l9_fw_patch`, not a third-party port.
Retain the BSD-3-Clause license when redistributing source or firmware.
