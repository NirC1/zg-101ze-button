// Run offline against the same library version as the bridge.
import assert from 'node:assert/strict';
import {addExternalDefinition, findByDevice, removeExternalDefinitions} from 'zigbee-herdsman-converters';
import definitions from './scene_button_0.mjs';

const lookup = (modelID, manufacturerName) => findByDevice({
    modelID, manufacturerName, endpoints: [], type: 'EndDevice',
    powerSource: 'Battery', getEndpoint: () => undefined,
});
const name = 'scene_button_0.mjs';
for (const definition of definitions) addExternalDefinition({...definition, externalConverterName: name});
try {
    const ota = await lookup('TS004F-SB5', 'ja5osu5g');
    assert.equal(ota.model, 'TS004F-SB5');
    assert.ok(ota.ota);
    assert.equal(ota.configure, undefined);
    assert.deepEqual(ota.exposes.map(x=>x.property), ['action','battery','voltage']);
    assert.notEqual((await lookup('TS004F-SB5','unrelated'))?.model, ota.model);
    const custom = await lookup('TS004F-SB0', 'ja5osu5g');
    assert.equal(custom.model, 'TS004F-SB0');
    assert.deepEqual(custom.exposes.map(x=>x.property), ['action','battery','voltage']);
    assert.equal(custom.configure, undefined);
    assert.ok(!custom.ota);
    for (const args of [['TS004F', '_TZ3000_ja5osu5g'], ['TS0044', '_TZ3000_kfu8zapd'],
                        ['TS004F-SB0', 'unrelated']]) {
        assert.notEqual((await lookup(...args))?.model, custom.model);
    }
    const msg = (data,n=1) => ({endpoint:{ID:1}, device:{ieeeAddr:'fixture'},type:'attributeReport',
                              meta:{zclTransactionSequenceNumber:n},data});
    assert.equal(definitions[0].fromZigbee, definitions[1].fromZigbee);
    const [actions, power] = definitions[0].fromZigbee;
    const event=(data,n)=>actions.convert(custom,msg(data,n));
    assert.deepEqual(event({presentValue:1},1),{action:'single'});
    assert.equal(event({presentValue:1},1),undefined);
    assert.deepEqual(event({presentValue:1},2),{action:'single'});
    assert.deepEqual(event({presentValue:2},3),{action:'hold'});
    assert.equal(event({presentValue:0},4),undefined);
    assert.equal(actions.convert(custom,{...msg({presentValue:1},5),type:'readResponse'}),undefined);
    assert.equal(actions.convert(custom,{...msg({presentValue:1},6),endpoint:{ID:2}}),undefined);
    assert.deepEqual(power.convert(custom,msg({batteryVoltage:29,batteryPercentageRemaining:161})),{voltage:2900,battery:80.5});
    assert.deepEqual(power.convert(custom,msg({batteryPercentageRemaining:0})),{battery:0});
    assert.equal(power.convert(custom,msg({batteryVoltage:255,batteryPercentageRemaining:255})),undefined);
    console.log('PASS. Identity, events, duplicate suppression, units, sentinel, no On/Off writes.');
} finally {
    removeExternalDefinitions(name);
}
