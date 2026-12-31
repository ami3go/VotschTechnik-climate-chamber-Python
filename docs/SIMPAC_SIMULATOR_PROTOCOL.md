# Standalone S!MPAC simulator protocol contract

This document describes the deliberately limited command subset implemented by
**VotschTechnikClimateChamber.simulator**. It is based on commands issued by
the repository's current public **ClimateChamber** API. It is not a claim of
full S!MPAC firmware emulation.

## Framing

- Request fields are ASCII and separated by byte **0xB6**.
- The request terminator is carriage return (**0x0D**, CR), not LF.
- The first field is a five-digit command identifier.
- The second field is the chamber index; the current driver always sends **1**.
- Remaining fields are command arguments.
- The simulator accepts at most 4096 request bytes and waits at most two
  seconds for a complete frame. A partial frame that misses the deadline is
  closed without an unbounded wait.
- A connection can carry multiple sequential requests. Clients may disconnect
  and reconnect; simulator state remains in memory until process restart.

Successful read response:

    1 0xB6 value CR

Successful write response:

    1 CR

The simulator rejects malformed, invalid and unsupported requests with a
non-success status field (**0 0xB6 reason CR**). The error text is diagnostic
simulator output, not a byte-for-byte emulation of every controller firmware
error payload. The public driver rejects any response whose first field is not
**1**.

## Implemented command matrix

| Command | Driver operation | Arguments after chamber index | Successful response |
|---:|---|---|---|
| 99997 | GET CHAMBER INFO | selector 1, 2 or 3 | model, year or serial |
| 11004 | GET CONTROL VARIABLE ACTUAL VALUE | variable 1 | measured temperature |
| 11002 | GET CONTROL VARIABLE SET POINT | variable 1 | temperature setpoint |
| 11001 | SET CONTROL VARIABLE SET POINT | variable 1, finite temperature | status only |
| 14007 | GET DIGITAL OUT NUMBER OF | none | configured output count |
| 14010 | GET DIGITAL OUT NAME | output number | simulator output label |
| 14003 | GET DIGITAL OUT VALUE | output number | 0 or 1 |
| 14001 | SET DIGITAL OUT VALUE / START MANUAL MODE | output number, 0 or 1 | status only |
| 11066 | GET GRADIENT UP VALUE | variable 1 | upward gradient |
| 11068 | SET GRADIENT UP VALUE | variable 1, finite gradient | status only |
| 11070 | GET GRADIENT DOWN VALUE | variable 1 | downward gradient |
| 11072 | SET GRADIENT DOWN VALUE | variable 1, finite gradient | status only |

The current driver's start() and stop() methods use command 14001 with output
number 1 and values 1/0. is_running reads output 1 through 14003. Outputs 7
and 8 are labels used by the driver's legacy compressed-air and dryer
conveniences; all output labels and states in the simulator are software-only
indicators and do not describe physical wiring.

## Deliberately unsupported

- 10012 (GET CHAMBER STATUS): the current public driver does not consume this
  command and the repository does not establish its response schema. The
  simulator does not guess it.
- Commands outside the matrix above, including program execution, alarms,
  messages, digital inputs and environmental channels not represented by the
  supported public driver API.

Unsupported commands are rejected, not silently mapped to a similar operation.

## Explicit identity

The simulator reports:

- Model: **SIMULATED LABEVENT SOFTWARE SIMULATOR**
- Year: **2099**
- Serial: **SIM-SIMPAC-0001**

This identity is intentionally unmistakable. The endpoint is software-only and
must not be treated as a physical chamber or as HIL qualification evidence.
