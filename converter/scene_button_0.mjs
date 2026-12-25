// Zigbee2MQTT receives telemetry. Only the device's own binding table controls lights.
import {presets as e} from 'zigbee-herdsman-converters/lib/exposes';
import {hasAlreadyProcessedMessage} from 'zigbee-herdsman-converters/lib/utils';

const events = {
    cluster: 'genMultistateInput', type: ['attributeReport'],
    convert(model, msg) {
        if (msg.type !== 'attributeReport' || msg.endpoint.ID !== 1) return;
        const value = msg.data.presentValue;
        if (value !== 1 && value !== 2) return;
        if (hasAlreadyProcessedMessage(msg, model, undefined, 'sb04-' + msg.device.ieeeAddr)) return;
        return {action: value === 1 ? 'single' : 'hold'};
    },
};
const power = {
    cluster: 'genPowerCfg', type: ['attributeReport', 'readResponse'],
    convert(model, msg) {
        if (msg.endpoint.ID !== 1) return;
        const {batteryVoltage: v, batteryPercentageRemaining: p} = msg.data;
        const result = {};
        if (Number.isInteger(v) && v >= 18 && v <= 36) result.voltage = v * 100;
        if (Number.isInteger(p) && p >= 0 && p <= 200) result.battery = p / 2;
        if (Object.keys(result).length) return result;
    },
};
const wired = {
    fingerprint: [{modelID:'TS004F-SB0', manufacturerName:'ja5osu5g'}],
    model: 'TS004F-SB0', vendor: 'Custom',
    description: 'ZG-101ZE sb0.4 with bound On/Off, actions and battery',
    fromZigbee:[events, power], toZigbee:[], ota:false,
    exposes:[e.action(['single', 'hold']), e.battery(), e.battery_voltage()],
};

// Only the new board profile has a signed OTA client. Stock and sb0.4a
// devices must never be offered one of the custom updates.
const wireless = {
    ...wired,
    fingerprint: [{modelID:'TS004F-SB5', manufacturerName:'ja5osu5g'}],
    model: 'TS004F-SB5',
    description: 'ZG-101ZE sb0.5 with bound On/Off, actions, battery and signed OTA',
    ota:true,
};
export default [wired, wireless];
