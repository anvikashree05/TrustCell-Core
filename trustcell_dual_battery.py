"""Live dual-battery auxiliary-load simulator driven by TrustCell MQTT telemetry.

Educational cell-equivalent, coulomb-counting model, not a physical pack or
validated electrical switching simulation.
"""
import time

class DualBattery:
    def __init__(self, primary_soc=82.0, backup_soc=100.0,
                 primary_capacity_ah=5.0, backup_capacity_ah=3.0,
                 auxiliary_load_a=1.0):
        self.primary_soc = float(primary_soc)
        self.backup_soc = float(backup_soc)
        self.primary_capacity_ah = float(primary_capacity_ah)
        self.backup_capacity_ah = float(backup_capacity_ah)
        self.auxiliary_load_a = float(auxiliary_load_a)
        self.last_monotonic = None
        self.last_source = None

    @staticmethod
    def flag(value):
        return value is True or (isinstance(value, str) and value.lower() == 'true')

    def update(self, telemetry, now=None):
        now = time.monotonic() if now is None else float(now)
        # Charge consumption since last telemetry is attributed to the previous
        # source, not retroactively to the new source after a switch.
        if self.last_monotonic is not None and self.last_source in ('PRIMARY', 'BACKUP'):
            elapsed = max(0.0, min(now - self.last_monotonic, 30.0))
            if self.last_source == 'PRIMARY':
                self.primary_soc = max(0.0, self.primary_soc -
                    self.auxiliary_load_a * elapsed / 3600 / self.primary_capacity_ah * 100)
            else:
                self.backup_soc = max(0.0, self.backup_soc -
                    self.auxiliary_load_a * elapsed / 3600 / self.backup_capacity_ah * 100)

        self.last_monotonic = now
        emergency = self.flag(telemetry.get('emergency_active'))
        isolated = self.flag(telemetry.get('primary_isolated'))
        backup = self.flag(telemetry.get('backup_active'))
        # The ESP32 reports switching state; Python mirrors it, not temperature
        # alone. No switching claims if these fields are absent.
        fields_present = all(k in telemetry for k in
            ('emergency_active', 'primary_isolated', 'backup_active'))
        if not fields_present:
            source = 'UNKNOWN'
        elif isolated and backup and emergency:
            source = 'BACKUP'
        elif not isolated and not backup and not emergency:
            source = 'PRIMARY'
        else:
            source = 'UNKNOWN'

        if source == 'PRIMARY' and self.primary_soc <= 0:
            source = 'UNPOWERED'
        if source == 'BACKUP' and self.backup_soc <= 0:
            source = 'UNPOWERED'
        self.last_source = source if source in ('PRIMARY', 'BACKUP') else None

        return {
            'model_primary_SoC_percent': round(self.primary_soc, 4),
            'model_backup_SoC_percent': round(self.backup_soc, 4),
            'model_active_source': source,
            'model_auxiliary_current_A': self.auxiliary_load_a,
            'model_primary_capacity_Ah': self.primary_capacity_ah,
            'model_backup_capacity_Ah': self.backup_capacity_ah,
            'model_type': 'live independent coulomb-counting simulation',
        }
