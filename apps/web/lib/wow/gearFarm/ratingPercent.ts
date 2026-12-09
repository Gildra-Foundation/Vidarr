export function ratingPercent(raw:number) {
  if(!Number.isFinite(raw) || raw<0)return NaN;
  let value=0,from=0;
  for(const [to,scale] of [[30,1],[40,0.9],[50,0.8],[60,0.7],[80,0.6],[200,0.5]]) {
    value+=(Math.min(raw,to)-from)*scale;
    if(raw<=to) break;
    from=to;
  }
  return value;
}
