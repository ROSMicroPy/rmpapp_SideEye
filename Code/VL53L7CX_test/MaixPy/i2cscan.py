"""Standalone MaixVision scan; no project modules or firmware files required.

Stop the running application first. Register probes use Linux I2C_RDWR directly
to avoid the MaixPy readfrom_mem binding on failed transactions.
XSHUT is asserted high at initialization and left high for hardware measurements.
"""
import struct
import time

# Standalone defaults match this project's STEVAL-VL53L9 wiring.
I2C_ID = 5
I2C_SCL = 'A15'
I2C_SDA = 'A27'
SENSOR_ENABLE_PIN = 'A23'
SENSOR_ADDRESS = 0x29
I2C_FREQUENCY = 400_000
READ_MODEL_ID = True


def read_register_linux(bus_id, address, register, size):
    """Combined pointer-write/read; OS failures become Python OSError.

    Native Linux i2c_msg/i2c_rdwr_ioctl_data layouts use native pointer alignment.
    Only the register index is written, never register data or firmware.
    """
    import ctypes
    import fcntl
    import os

    class Message(ctypes.Structure):
        _fields_ = [('addr', ctypes.c_uint16), ('flags', ctypes.c_uint16),
                    ('len', ctypes.c_uint16), ('buf', ctypes.c_void_p)]

    class Transfer(ctypes.Structure):
        _fields_ = [('msgs', ctypes.POINTER(Message)), ('nmsgs', ctypes.c_uint32)]

    index = (ctypes.c_ubyte * 2)(register >> 8, register & 255)
    result = (ctypes.c_ubyte * size)()
    messages = (Message * 2)(
        Message(address, 0, 2, ctypes.addressof(index)),
        Message(address, 1, size, ctypes.addressof(result)))
    transfer = Transfer(messages, 2)
    fd = os.open('/dev/i2c-%d' % bus_id, os.O_RDWR)
    try:
        count = fcntl.ioctl(fd, 0x0707, transfer)  # I2C_RDWR
        if count != 2:
            raise OSError('Incomplete I2C transfer: %s/2 messages' % count)
        return bytes(result)
    finally:
        os.close(fd)


def probe_vl53l9(bus_id, address):
    return struct.unpack('<I', read_register_linux(bus_id, address, 0x0000, 4))[0]


def main(settings=None, read_model_id=READ_MODEL_ID):
    from maix import err
    from maix.peripheral import gpio, pinmap, i2c

    def setting(name):
        return getattr(settings, name) if settings is not None else globals()[name]

    bus_id = setting('I2C_ID')
    address = setting('SENSOR_ADDRESS')
    pin = setting('SENSOR_ENABLE_PIN')
    print('VL53L9 bus diagnostic: I2C%d, SCL=%s SDA=%s XSHUT=%s, expected=0x%02x' %
          (bus_id, setting('I2C_SCL'), setting('I2C_SDA'), pin, address), flush=True)
    print('Camera and firmware upload disabled. Model-ID read:', read_model_id, flush=True)
    for name, function in ((setting('I2C_SCL'), 'SCL'), (setting('I2C_SDA'), 'SDA')):
        err.check_raise(pinmap.set_pin_function(name, 'I2C%d_%s' % (bus_id, function)), 'I2C pin mapping failed')
    gpio_name = 'GPIO' + pin
    err.check_raise(pinmap.set_pin_function(pin, gpio_name), 'XSHUT pin mapping failed')
    enable = gpio.GPIO(gpio_name, gpio.Mode.OUT)
    enable.value(1)
    try:
        time.sleep(0.100)
        bus = i2c.I2C(bus_id, i2c.Mode.MASTER, freq=setting('I2C_FREQUENCY'))
        addresses = bus.scan()
        print('Scan results (7-bit):', ', '.join('0x%02x' % a for a in addresses) or 'none', flush=True)
        for a in addresses:
            label = {0x29: 'VL53L9 candidate', 0x55: 'STEVAL EEPROM memory',
                     0x5d: 'STEVAL EEPROM identification page'}.get(a, 'other device')
            print('  0x%02x - %s' % (a, label), flush=True)
        if address not in addresses:
            print('No bare-read scan response at 0x%02x; register probe is needed to confirm communication.' % address, flush=True)
        if read_model_id:
            print('Linux combined register probe at 0x%02x (independent of scan)...' % address, flush=True)
            try:
                model = probe_vl53l9(bus_id, address)
                print('Model ID: 0x%08x (expected 0x53334c39)' % model, flush=True)
                if model == 0x53334c39:
                    state = read_register_linux(bus_id, address, 0x008c, 1)[0]
                    print('FSM state: %d (1=ready to boot, 2=standby, 3=streaming)' % state, flush=True)
                else:
                    print('Unexpected model ID; do not upload firmware.', flush=True)
            except OSError as exc:
                print('Register probe failed: %s. No firmware uploaded.' % exc, flush=True)
                print('Check sensor-side SDA/SCL and ACK with a logic analyzer.', flush=True)
        else:
            print('Register probe disabled; scan alone is not a model-ID check.', flush=True)
    finally:
        enable.value(1)
        print('Scan finished; XSHUT left high (sensor enabled).', flush=True)


if __name__ == '__main__':
    main()
