import csv
import math
import random
import time
from dataclasses import dataclass

# ======================== CONSTANTS & CONFIG ========================
NOMINAL_V = 220.0   # 220V 3-phase per PRD Section 3.2
NOMINAL_F = 60.0    # 60Hz US Grid
LIM_DV = 5.0        # Max voltage delta (%)
LIM_DF = 0.2        # Max frequency delta (Hz)
LIM_DPH = 10.0      # Max phase angle delta (deg)
MAX_CURRENT = 15.0  # Over-current fault threshold (A)

OK, WARN, BAD, GREY, ESTOP = "#2e9e4f", "#d97706", "#c0392b", "#6b7280", "#7b0d0d"
FONT = "Segoe UI"


# ======================== 1. DATA TRANSFER OBJECT ========================
@dataclass
class TelemetryReading:
    timestamp: str
    grid_v: float
    gen_v: float
    grid_f: float
    gen_f: float
    grid_i: float
    gen_i: float
    phase: float
    active_power: float    # Watts (W)
    reactive_power: float  # Volt-Amperes Reactive (VAR)


# ======================== 2. HARDWARE & LOGIC CLASSES ========================
class InverterDrive:
    """Represents VFD 1 (Motor) and VFD 2 (Generator) per PRD Section 3.2."""
    def __init__(self, drive_id: str, role: str):
        self.drive_id = drive_id
        self.role = role  # "MOTOR" or "GENERATOR"
        self.target_rpm = 0.0
        self.target_p = 0.0
        self.target_q = 0.0
        self.is_enabled = False

    def set_speed(self, rpm: float):
        self.target_rpm = rpm

    def set_power_setpoint(self, p_watts: float, q_vars: float):
        self.target_p = p_watts
        self.target_q = q_vars

    def enable(self):
        self.is_enabled = True

    def disable(self):
        self.is_enabled = False
        self.target_rpm = 0.0


class SensorNode:
    """Interfaces with hardware sensors (or simulates telemetry in --sim mode)."""
    def __init__(self, sensor_id: str, sim_mode: bool = True):
        self.sensor_id = sensor_id
        self.sim_mode = sim_mode
        self.is_online = True
        self.last_heartbeat = time.time()

    def check_health(self) -> bool:
        self.last_heartbeat = time.time()
        return self.is_online

    def read_telemetry(self, motor_vfd: InverterDrive, gen_vfd: InverterDrive,
                       manual_override: dict | None = None) -> TelemetryReading:
        self.last_heartbeat = time.time()
        ts = time.strftime("%H:%M:%S")

        if manual_override:
            gv, genv = manual_override["grid_v"], manual_override["gen_v"]
            gf, genf = manual_override["grid_f"], manual_override["gen_f"]
            gi, geni = manual_override["grid_i"], manual_override["gen_i"]
            ph = manual_override["phase"]
        elif self.sim_mode:
            # Simulate realistic 220V / 60Hz dynamics based on VFD RPM
            gv = NOMINAL_V + random.uniform(-0.8, 0.8)
            gf = NOMINAL_F + random.uniform(-0.03, 0.03)
            if motor_vfd.is_enabled:
                speed_ratio = motor_vfd.target_rpm / 1800.0  # 1800 RPM = 60Hz synchronous
                genv = NOMINAL_V * speed_ratio + random.uniform(-1.2, 1.2)
                genf = NOMINAL_F * speed_ratio + random.uniform(-0.05, 0.05)
                geni = max(0.5, (gen_vfd.target_p / (math.sqrt(3) * max(genv, 1))) + random.uniform(-0.1, 0.1))
                gi = geni + random.uniform(-0.05, 0.05)
                ph = random.uniform(-4.0, 4.0) if abs(genf - gf) < 0.2 else random.uniform(-45.0, 45.0)
            else:
                genv, genf, geni, gi, ph = 0.0, 0.0, 0.0, 0.0, 0.0
        else:
            # Placeholder for serial/Modbus PLC hardware read
            gv, genv, gf, genf, gi, geni, ph = 220.0, 220.0, 60.0, 60.0, 0.0, 0.0, 0.0

        # 3-Phase Active (P) and Reactive (Q) Power calculations (PRD Section 1.4)
        rad = math.radians(ph)
        apparent_power = math.sqrt(3) * genv * geni
        p_watts = apparent_power * math.cos(rad)
        q_vars = apparent_power * math.sin(rad)

        return TelemetryReading(
            timestamp=ts, grid_v=round(gv, 2), gen_v=round(genv, 2),
            grid_f=round(gf, 2), gen_f=round(genf, 2),
            grid_i=round(gi, 2), gen_i=round(geni, 2),
            phase=round(ph, 2), active_power=round(p_watts, 1),
            reactive_power=round(q_vars, 1)
        )


class SyncMonitor:
    """Evaluates generator vs. grid synchronization tolerances (PRD Section 1.4)."""
    def __init__(self, max_dv=LIM_DV, max_df=LIM_DF, max_dph=LIM_DPH):
        self.max_dv = max_dv
        self.max_df = max_df
        self.max_dph = max_dph

    def evaluate_sync(self, r: TelemetryReading) -> tuple[bool, float, float, float]:
        dv = abs(r.gen_v - r.grid_v) / r.grid_v * 100 if r.grid_v else 999.0
        df = abs(r.gen_f - r.grid_f)
        dph = abs((r.phase + 180) % 360 - 180)
        in_sync = (dv <= self.max_dv) and (df <= self.max_df) and (dph <= self.max_dph) and (r.gen_v > 50)
        return in_sync, dv, df, dph


class DataLogger:
    """Records timestamped telemetry and exports CSV files (US5, US12, US14)."""
    def __init__(self):
        self.readings: list[TelemetryReading] = []
        self.events: list[str] = []

    def log_reading(self, reading: TelemetryReading):
        self.readings.append(reading)

    def log_event(self, message: str):
        entry = f"[{time.strftime('%H:%M:%S')}] {message}"
        self.events.append(entry)

    def export_csv(self, filepath: str):
        with open(filepath, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Timestamp", "Grid_V", "Gen_V", "Grid_Hz", "Gen_Hz",
                "Grid_A", "Gen_A", "Phase_Deg", "Active_Power_W", "Reactive_Power_VAR"
            ])
            for r in self.readings:
                writer.writerow([
                    r.timestamp, r.grid_v, r.gen_v, r.grid_f, r.gen_f,
                    r.grid_i, r.gen_i, r.phase, r.active_power, r.reactive_power
                ])


class SystemController:
    """Orchestrates state, safety interlocks, VFDs, and sensors (Sequence Diagrams 1-3)."""
    def __init__(self):
        self.state = "IDLE"  # IDLE | RUNNING | SYNCED | FAULT_LOCKOUT
        self.grid_relay_closed = False
        self.max_current_limit = MAX_CURRENT

        self.vfd_motor = InverterDrive("VFD-1", "MOTOR")
        self.vfd_gen = InverterDrive("VFD-2", "GENERATOR")
        self.sensors = SensorNode("SENSOR-BUS-1", sim_mode=True)
        self.sync_monitor = SyncMonitor()
        self.logger = DataLogger()

    def start_system(self, rpm: float, p_set: float, q_set: float, i_limit: float) -> tuple[bool, str]:
        if self.state == "FAULT_LOCKOUT":
            return False, "Cannot start while in FAULT_LOCKOUT. Reset fault first."
        if not self.sensors.check_health():
            self.trigger_fault("SENSOR_OFFLINE")
            return False, "Sensor health check failed."

        self.max_current_limit = i_limit
        self.vfd_motor.set_speed(rpm)
        self.vfd_gen.set_power_setpoint(p_set, q_set)
        self.vfd_motor.enable()
        self.vfd_gen.enable()
        self.state = "RUNNING"
        self.logger.log_event(f"System STARTED (Target: {rpm} RPM, P={p_set}W, Q={q_set}VAR)")
        return True, "System running."

    def stop_system(self):
        self.grid_relay_closed = False
        self.vfd_motor.disable()
        self.vfd_gen.disable()
        if self.state != "FAULT_LOCKOUT":
            self.state = "IDLE"
        self.logger.log_event("System STOPPED normally; Grid relay opened.")

    def attempt_grid_sync(self) -> tuple[bool, str]:
        if self.state != "RUNNING" or not self.logger.readings:
            return False, "System must be RUNNING with active telemetry to sync."
        latest = self.logger.readings[-1]
        in_sync, dv, df, dph = self.sync_monitor.evaluate_sync(latest)
        if not in_sync:
            self.logger.log_event(f"Grid sync BLOCKED (ΔV={dv:.1f}%, Δf={df:.2f}Hz, φ={dph:.1f}°)")
            return False, f"Out of sync tolerances (ΔV={dv:.1f}%, Δf={df:.2f}Hz, φ={dph:.1f}°)."

        self.grid_relay_closed = True
        self.state = "SYNCED"
        self.logger.log_event("Grid Relay CLOSED - Synchronized with Grid.")
        return True, "Synchronized and connected to Grid!"

    def trigger_fault(self, reason: str):
        self.grid_relay_closed = False
        self.vfd_motor.disable()
        self.vfd_gen.disable()
        self.state = "FAULT_LOCKOUT"
        self.logger.log_event(f"FAULT TRIP [{reason}] - Both VFDs disabled & Grid isolated!")

    def reset_fault(self):
        if self.state == "FAULT_LOCKOUT":
            self.state = "IDLE"
            self.logger.log_event("Fault cleared by operator; returned to IDLE.")

    def poll_cycle(self, manual_override: dict | None = None) -> TelemetryReading:
        reading = self.sensors.read_telemetry(self.vfd_motor, self.vfd_gen, manual_override)
        self.logger.log_reading(reading)

        # Automated Over-Current / Sensor Fault Protection (Sequence Diagram 3)
        if self.state in ("RUNNING", "SYNCED"):
            if reading.gen_i > self.max_current_limit or reading.grid_i > self.max_current_limit:
                self.trigger_fault(f"OVER_CURRENT ({reading.gen_i}A > {self.max_current_limit}A)")
            elif not self.sensors.is_online:
                self.trigger_fault("SENSOR_HEARTBEAT_LOST")
        return reading

