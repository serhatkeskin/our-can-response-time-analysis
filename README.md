# CAN response time analysis

A seven-message chassis bus runs at **55.15% load**, yet TorqueLimit can miss its 850 µs deadline. This command-line tool computes worst-case latency for each ID, searches for a passing priority assignment and checks both schedules against the same jittered releases.

![Two simulated arbitration sequences for TorqueLimit before and after the priority change](docs/chassis.svg)

In this replay Steering starts at 45 µs. TorqueLimit queues at 100 µs and must wait for Steering to finish, even after the priority change. WheelSpeed wins the next arbitration in both schedules. Moving TorqueLimit ahead of YawRate and Inverter then saves 230 + 270 µs.

## Run locally

Python 3.10+ and the standard library suffice. Run from the repository root.

```sh
python3 -m unittest -v
python3 -m can_rta examples/chassis.json
python3 -m can_rta examples/chassis.json --trials 100 --seed 19 --json > report.json
python3 -m can_rta examples/davis.json --duration-us 7000 --trials 0
```

Both example inputs deliberately exit **1**. The exit code always refers to the original assignment unless a validation error takes precedence. Install with `python3 -m pip install .` in a virtual environment to use `can-rta` from other directories.

| Exit | Meaning |
| --- | --- |
| 0 | All current bounds meet deadlines and sampled responses stay within bounds |
| 1 | At least one current bound exceeds its deadline or could not be established |
| 2 | Invalid input or arguments |
| 3 | A simulated response exceeds its analytical bound in either assignment |

## Chassis case study

The figure shows one aligned replay. The table covers the default 100 ms run plus ten independently phased 100 ms runs, with seeds 42 through 51. The data are synthetic.

| TorqueLimit | Current | Proposed |
| --- | ---: | ---: |
| CAN ID | 0x310 | 0x110 |
| Worst-case response bound | 1600 µs | 830 µs |
| Deadline slack | −750 µs | +20 µs |
| Peak observed response | 1306.585 µs | 780.613 µs |
| Simulated deadline misses | 33 / 550 | 0 / 550 |

The change also moves YawRate to 0x180, Steering to 0x220 and Inverter to 0x310. All seven revised bounds pass. The 20 µs minimum margin leaves little room for extra delay. Review identifier ownership, receive filters, gateways and timing assumptions before adopting any proposal. The tool works offline and leaves the input untouched.

## Input and output

A JSON matrix defines one Classical CAN bus. Integer bitrate is in bits per second (1–1,000,000). Every frame needs a unique name and a unique standard identifier, supplied as a decimal integer or hexadecimal string. Names start with an ASCII letter and allow up to 47 more letters, digits, dots, underscores or hyphens.

```json
{
  "bitrate": 500000,
  "frames": [
    {"name":"TorqueLimit", "can_id":"0x310", "dlc":4,
     "period_us":2000, "deadline_us":850, "jitter_us":100}
  ]
}
```

DLC ranges from 0 to 8. Times are integer microseconds. Period and deadline must be positive. Jitter defaults to zero and must be nonnegative and less than the period. Deadlines may exceed periods. Response runs from the nominal event through release jitter, queueing, transmission and the three intermission bits.

- **RTA** compares the bound to the deadline. Equality passes. MISS means the bound exceeds the deadline. The late count records actual violations in the simulated traffic.
- **Check** compares the largest sample to the bound. OK can coexist with MISS. UNKNOWN bounds produce UNCHECKED, with a reason printed below the table.
- **JSON** includes busy-period length, number of instances, worst zero-based instance index, and the nominal, ready, start and finish times of each peak. A null peak seed denotes the aligned run. The changes map lists old and new IDs by name.

## Timing model

The implementation follows [Davis, Burns, Bril and Lukkien (2007)](https://doi.org/10.1007/s11241-007-9012-7), revising the [Tindell, Burns and Wellings analysis](https://doi.org/10.1016/B978-0-08-042237-4.50010-X). The [York worked example, slides 20–25](https://www-users.york.ac.uk/~rd17/papers/UpdatedCANPresentation.pdf) is a regression fixture. In the 7 ms busy period, the simulator transmits `A B C A B A C`. The two C responses are 3 and 3.5 ms. Checking only the first would miss the 3.25 ms deadline failure.

For frame m, H contains all smaller IDs. B is the longest single lower-priority transmission, or zero. T is the period, J is release jitter, and τ is one bit time. With s = 34 + 8 × DLC stuffable bits, the transmission budget C is (s + floor((s − 1)/4) + 13) × τ. All decisions use integer ticks with 1,000,000 ticks per bit and bitrate ticks per microsecond.

```text
N_i(t) = ceil((t + J_i) / T_i)
L      = B + sum over i in H ∪ {m} of N_i(L) × C_i
Q      = N_m(L)
w(q)   = B + q × C_m + sum over i in H of N_i(w(q) + τ) × C_i
R      = max over q = 0 .. Q−1 of J_m + w(q) − q × T_m + C_m
```

Iterate L from C_m to find the busy period. Solve each wait from at least B + q × C_m, reusing the previous wait as a lower bound. The extra bit includes arrivals on the arbitration boundary. A priority level above 100% utilization or exceeding 100,000 fixed-point evaluations returns UNKNOWN. A full bus at exactly 100% can still yield a finite fixed point.

Audsley's algorithm fills the largest remaining ID first. For each candidate, the remaining unassigned messages interfere and the longest already assigned transmission blocks. The test only needs these sets. The search prefers retaining each slot's owner and checks the full proposal again. A proposal carries no minimum-change guarantee. Failure to find one can also reflect an analysis limit.

## Validation scope

The event simulator uses a future release heap and a priority queue with FIFO ordering per ID. An aligned run gives each first release maximum jitter and all later releases zero jitter. Each random run draws uniform phases in [0, T) and independent delays in [0, J] on the tick grid. Streams are keyed by seed and message name so changing IDs preserves the traffic. Each run starts idle, admits nominal events in the specified half-open window and drains outstanding work. Finite runs can expose counterexamples but cannot establish schedulability.

Both paths assume independent periodic sources, lossless priority queues, non-preemptive arbitration, worst-case stuffing and an error-free bus. They exclude FIFO controller inversions, retransmissions, extended IDs, remote frames, CAN FD and application processing after reception. Controller or bus measurements are needed to justify these assumptions for a vehicle.
