export default function Image({priority,fill,unoptimized,loader,style,...props}:any){
  return <img {...props} style={fill?{position:"absolute",inset:0,width:"100%",height:"100%",...style}:style}/>;
}
