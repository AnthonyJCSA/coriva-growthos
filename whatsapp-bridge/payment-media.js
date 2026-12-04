'use strict';
const MAX_B64=2796204;
function validMedia(media){return Boolean(media&&/^image\/(png|jpeg|webp)$/.test(media.mime)&&typeof media.data==='string'&&media.data.length>0&&media.data.length<=MAX_B64&&/^[A-Za-z0-9+/]+={0,2}$/.test(media.data));}
async function sendReply(client,MessageMedia,from,answer){
  if(answer.media){
    if(!validMedia(answer.media))throw Error('Invalid payment media');
    const media=answer.media;
    return await client.sendMessage(from,new MessageMedia(media.mime,media.data,'QR-CORIVA'),{caption:answer.reply,sendSeen:false});
  }
  return await client.sendMessage(from,answer.reply,{sendSeen:false});
}
module.exports={MAX_B64,validMedia,sendReply};
