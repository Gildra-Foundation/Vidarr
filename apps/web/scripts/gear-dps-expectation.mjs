// Independent string expectation for browser assertions. Round tiny values
// with toPrecision before applying the locale's decimal separator.
export function expectedDps(n,lang) {
  if(!n)return "0";
  if(Math.abs(n)>=0.01)return n.toLocaleString(lang,{maximumFractionDigits:2});
  const text=Math.abs(n)<0.00001
    ? n.toExponential(1).replace(/\.0e/,"e").replace("e","E")
    : String(Number(n.toPrecision(2)));
  return lang==="ru"?text.replace(".",","):text;
}
