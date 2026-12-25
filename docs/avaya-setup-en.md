# Avaya IP Office Setup Guide for Raneen SMDR

## Recommended mode: Receive (Avaya sends)
1. Back up the IP Office configuration.
2. In IP Office Manager: System > SMDR.
3. Output = **SMDR Only**.
4. IP Address = the Windows PC running Raneen SMDR (not the PBX).
5. TCP Port = same port as in Raneen SMDR settings (default 9000).
6. Records to Buffer: per your policy (default 500).
7. Save/Merge per your permissions.
8. In Raneen SMDR: Settings > Connection > Receive mode, Avaya IP,
   same port, then Save & Apply.
9. The installer already created an inbound firewall rule for the
   collector program (Private/Domain profiles); the app additionally
   accepts records only from the configured Avaya IP. Never expose
   the port to the internet.
10. Make and end a test call; it must appear in Call Logs.
    "Listening" alone is not proof of delivery — the record is.

## Connect mode (app connects)
1. IP Office Manager: System > SMDR, Output = SMDR Only,
   IP Address = 0.0.0.0, agreed port.
2. In Raneen SMDR choose Connect mode with the Avaya IP and port.
3. No inbound firewall opening is needed.

## Notes
- Do not run two collectors on one SMDR source without testing.
- Set the PBX clock/time zone; record times come from the PBX clock.
- Long outages can overflow the PBX buffer and lose oldest records.
