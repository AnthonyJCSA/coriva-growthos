'use strict';
const test=require('node:test');const assert=require('node:assert/strict');
const {privateType,isPrivateInbound,stableEventId,acceptableReply}=require('./policy');
test('solo mensajes privados entrantes (incluye @lid) y excluye otros tipos',()=>{
  const m={from:'51987654321@c.us',fromMe:false,id:{_serialized:'true_A_1'}};
  assert.equal(isPrivateInbound(m),true);
  assert.equal(isPrivateInbound({...m,from:'12453225566@lid'}),true);
  for(const from of ['123@g.us','status@broadcast','456@newsletter','123@foo.com'])assert.equal(isPrivateInbound({...m,from}),false);
  assert.equal(isPrivateInbound({...m,fromMe:true}),false);
});
test('se acepta _serialized, nuevo $1 y fallback de id.id',()=>{
  const base={from:'123@lid',fromMe:false,timestamp:1234};
  assert.equal(stableEventId({...base,id:{_serialized:'abc_123'}}),'abc_123');
  assert.equal(stableEventId({...base,id:{$1:'abc_lid'}}),'abc_lid');
  const fallback=stableEventId({...base,id:{id:'HEXMESSAGEID'}});
  assert.match(fallback,/^[a-f0-9]{64}$/);
  assert.equal(stableEventId({...base,id:{id:'HEXMESSAGEID'}}),fallback);
  assert.equal(stableEventId({...base,id:{}}),null);
  assert.equal(stableEventId({...base,id:{$1:'x'.repeat(230)}}).length,64);
});
test('respuesta automatica requiere autorización de backend',()=>{
  assert.equal(acceptableReply({send:false,reply:'hola'}),false);
  assert.equal(acceptableReply({send:true,reply:'hola',message_id:'42'}),true);
  assert.equal(acceptableReply({send:true,reply:'x'.repeat(651),message_id:'42'}),false);
});
