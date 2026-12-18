# Thermal configuration

| CPU trip °C | BIG cap MHz | LITTLE cap MHz |
|---:|---:|---:|
| 95 | 1704 | 1500 |
| 96 | 1300 | 1400 |
| 97 | 800 | 1200 |
| 98 | 800 | 1000 |
| 99 | 800 | 400 |

The matching device-tree trigger temperatures are changed as well. A separate hotplug threshold is set to remove BIG cores at 98°C and restore below 93°C. The higher original trigger entries at 100, 105 and 115°C retain their original enable states. Whether the stages, hotplug and independent emergency protections respond as expected on physical hardware has not been established. The 1°C spacing permits skipped or overlapping stages due to sampling, temperature changes and sensor calibration. Do not rely on every stage being observed.

The GPU driver requests its original thermal caps at revised stages of 95, 98, 100, 105 and 110°C, respectively 544, 350, 266, 266 and 266 MHz. This uses a separate GPU sensor. Other restrictions may apply first. IPA settings, including the 3500 mW TDP, remain unchanged. CPU, GPU and battery temperatures are not interchangeable.

Only 95–99°C trip readback and an observed run through a sampled 92°C without CPU cooling states have been reported. Do not deliberately hold the phone at extreme temperature to verify protection. This policy materially increases heat exposure and its safety has not been established.
