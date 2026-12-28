# COMPASS technical overview

Prepared December 17, 2026. Source numbers refer to `engineering/registers/registers.xlsx`.
This is an independent student summary of public documents. It is not an MTO document.

## Summary

COMPASS is MTO's traffic management system for provincial freeways. It detects problems,
lets operators confirm them on camera, and tells drivers through roadside signs and Ontario 511 [S01].
Highway 401 in Toronto has had it since early 1991 [S02, S03].

The public technical sources are old (1999 and 2008). They explain how the system works, but
current equipment types and counts need to be confirmed with MTO.

## How the parts work together

| Step | Subsystem | What the sources say |
|---|---|---|
| 1. Measure | Vehicle detectors | Detectors in the pavement or on roadside structures supply volume, speed and occupancy [S02]. In 1999, loops were about 0.3 miles (0.5 km) apart in every lane [S03]. |
| 2. Detect | Central software | Incidents are found by automatic algorithms, by operators watching cameras, and by phone or radio reports [S02, S03]. The 2008 design names the APID and McMaster algorithms [S02, s. 4.1, 4.2, 6.1]. |
| 3. Confirm | CCTV cameras | An operator checks the camera, then enters the location and type of incident [S03]. |
| 4. Respond | Message signs | Congestion, travel time and queue messages can be automatic. Incident messages need operator confirmation [S02, s. 6.5]. |
| 5. Share | Centre-to-centre links, web and 511 | Events are passed to other traffic centres and to public channels through a one-way outbound connection [S02, s. 4.3, 4.4, 6.8, 6.9]. |
| 6. Maintain | Fault and repair records | The design logs device faults and exchanges repair data with maintenance systems [S02, s. 6.2, 6.7]. |

**Why step 4 is split.** A wrong congestion message is a nuisance. A wrong incident message can send
drivers into the problem, so a person checks it first. This project follows the same idea: its alerts
recommend a review and never trigger an action.

**Why Highway 401 is unusual.** The original goal was to balance traffic between the express and
collector lanes. Incident detection was added later [S03].

## Related functions

- **Queue warning.** The end of a queue is found by comparing occupancy at consecutive detectors [S02, s. 4.1].
- **Ramp metering.** Entry rates depend on conditions on the freeway and the ramp [S02, s. 4.1, 6.1]. The sources do not say whether ramp metering operates in this corridor.
- **Travel time, smart work zones and border information.** MTO lists these as current services [S01].

## Communication and electrical infrastructure

- Communication ran over fibre in 1999 [S03]. Field controllers used Ethernet and RS-232 in the 2008 design, with NTCIP planned for signs [S02].
- MTO publishes a contract provision on NTCIP for sign controllers (SSP 168F32, July 2009) [S08].
- The sources opened do not describe the roadside power supply, cabinet layout or backup power. The project's electrical design is therefore conceptual and is not based on COMPASS documents.

## Maintenance

- In 1999, installation contracts required 2 to 3 years of contractor maintenance, excluding weather and traffic damage [S03].
- Contractors supplied data on new equipment, and MTO kept its own configuration database [S03]. This supports the project's asset register and its "update the asset record" step.
- Current MTO contract provisions cover interference with ATMS operations (168F10), quality control and documentation for ATMS work (168F14), and accidental damage to existing ATMS plant (168S20) [S08].

ATMS means Advanced Traffic Management System, the term MTO uses in contract documents.

## Documented system and student project

| Function | COMPASS, as documented | This project |
|---|---|---|
| Traffic detection | Measures real traffic | Uses MTO annual volumes and simulated speeds |
| Incident detection | Algorithms and operators | Reads events already published on Ontario 511 |
| Camera confirmation | Operators control cameras | Shows public camera locations only |
| Sign messages | Posts messages | None. No link to any sign |
| Maintenance records | Real equipment | Conceptual assets and simulated records |

## Still to confirm

- Current detector types, spacing and equipment counts in the corridor. A search extract of an archived MTO page reports 94 cameras, 33 signs and over 3,100 detectors in December 2002. The page could not be opened, so these figures are not used.
- Whether ramp metering or queue warning operates in the corridor.
- Roadside power and cabinet standards.
