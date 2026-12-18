/** Decode the OpenAI-compatible gateway protocol without forwarding reasoning,
 * provider errors or other metadata to the OpenUI renderer. */
export async function* gatewayContent(response:Response):AsyncGenerator<string> {
  const reader=response.body!.getReader(),decoder=new TextDecoder();
  let buffer="";
  function content(line:string):string|undefined {
    const trimmed=line.trim();
    if(!trimmed.startsWith("data:"))return;
    const data=trimmed.slice(5).trim();
    if(!data||data==="[DONE]")return;
    const event=JSON.parse(data);
    if(event.error)throw Error("Gateway reported a stream error");
    const chunk=event.choices?.[0]?.delta?.content;
    return typeof chunk==="string"&&chunk.length?chunk:undefined;
  }
  try{
    while(true){
      const {done,value}=await reader.read();
      buffer+=decoder.decode(value,{stream:!done});
      const lines=buffer.split("\n");
      buffer=done?"":lines.pop()??"";
      for(const line of lines){const chunk=content(line);if(chunk)yield chunk;}
      if(done)break;
    }
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock();}
}
