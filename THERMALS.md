# Thermal configuration

Both versions allow higher temperatures than Samsung's kernel. That means more heat for the phone and less time to react. Whether it is safe in the long run has not been established. Don't hold a phone at these temperatures on purpose.

## Version 2: gradual

| | CPU | GPU |
|---|---|---|
| Limit | 98 °C | 95 °C |
| How often it looks | Every 20 ms from 8 °C below the limit, otherwise every 0.5 s | The same |
| At the limit, or about to reach it within 0.1 s | One speed step less, three if it is 3 °C above | One step less |
| 2 °C below the limit | One step back every 0.2 s | The same |
| Lowest speed | Big cores 800 MHz. The small cores lose a quarter as many steps, down to 400 MHz once the big ones are at 800 | 350 MHz |

It counts down from the speed that you have set, and puts its limit back if an app overwrites it. Behind it are fixed stages, in case it isn't enough:

| CPU °C | Big cores | Small cores |
|---:|---:|---:|
| 101 | 1300 MHz | 1400 MHz |
| 102 | 800 MHz | 1200 MHz |
| 103 | 800 MHz, then switched off until 95 °C | 1000 MHz |
| 104 | 800 MHz | 400 MHz |
| 115 | The hardware switches the phone off | |

The GPU's own fixed stages stay behind it: 350 MHz at 98 °C and 266 MHz from 100 °C. The RAM goes from 1812 to 1552 MHz at heat level 6 of 7, which the RAM chips report themselves. Samsung lowers it at level 4.

**Seen on the phone:** in a CPU load of about 5 seconds it went from 35 to 93 °C in 4 seconds, one step down from 2100 to 2000 MHz at 93 °C, and back up a second later. It stepped down before the limit because the temperature was climbing fast. **Not measured:** where it settles in a long load. In an emulator with a simple heat model, a warm phone kept 1783 MHz on the big cores with it, against 1724 MHz with version 1's stages, and a game kept 761 MHz on the GPU against 604 MHz. Those numbers compare the two methods and don't predict a real phone.

## Version 1: fixed stages

| CPU trip °C | Big cap MHz | Small cap MHz |
|---:|---:|---:|
| 95 | 1704 | 1500 |
| 96 | 1300 | 1400 |
| 97 | 800 | 1200 |
| 98 | 800 | 1000 |
| 99 | 800 | 400 |

The big cores are switched off at 98 °C and come back below 93 °C. The higher original trigger entries at 100, 105 and 115 °C keep their original states. The GPU stages are at 95, 98, 100, 105 and 110 °C with caps of 544, 350, 266, 266 and 266 MHz.

In both versions Samsung's power allocator (IPA) and its 3500 mW TDP are unchanged. CPU, GPU and battery temperatures are not interchangeable.
