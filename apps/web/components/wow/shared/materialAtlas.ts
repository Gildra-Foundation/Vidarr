const frame = {"path": "/assets/wow/slim/characters/controls/frames/characters-icon.webp", "width": 256, "height": 256, "window": {"sourceSize": {"width": 256, "height": 256}, "bounds": {"left": 37, "top": 41, "right": 218, "bottom": 215}, "polygon": [[52, 41], [52, 43], [45, 46], [39, 52], [37, 57], [37, 196], [41, 204], [46, 209], [53, 212], [53, 215], [203, 215], [203, 212], [210, 209], [214, 205], [218, 197], [218, 58], [215, 51], [210, 46], [203, 43], [203, 41]], "clip": "polygon(8.287% 0.000%, 8.287% 1.149%, 4.420% 2.874%, 1.105% 6.322%, 0.000% 9.195%, 0.000% 89.080%, 2.210% 93.678%, 4.972% 96.552%, 8.840% 98.276%, 8.840% 100.000%, 91.713% 100.000%, 91.713% 98.276%, 95.580% 96.552%, 97.790% 94.253%, 100.000% 89.655%, 100.000% 9.770%, 98.343% 5.747%, 95.580% 2.874%, 91.713% 1.149%, 91.713% 0.000%)", "css": {"--frame-top": "16.016%", "--frame-right": "14.844%", "--frame-bottom": "16.016%", "--frame-left": "14.453%", "--frame-clip": "polygon(8.287% 0.000%, 8.287% 1.149%, 4.420% 2.874%, 1.105% 6.322%, 0.000% 9.195%, 0.000% 89.080%, 2.210% 93.678%, 4.972% 96.552%, 8.840% 98.276%, 8.840% 100.000%, 91.713% 100.000%, 91.713% 98.276%, 95.580% 96.552%, 97.790% 94.253%, 100.000% 89.655%, 100.000% 9.770%, 98.343% 5.747%, 95.580% 2.874%, 91.713% 1.149%, 91.713% 0.000%)"}}} ;
import type {CSSProperties} from "react";
export {default as materialStyles} from "./material/material.module.css";
const pct=(v:number)=>v*100+"%";
export function materialIconFrameStyle(_kit: "characters", size = 52): CSSProperties {
  const { left, top, right, bottom } = frame.window.bounds;
  return {
    "--material-icon-size": `${size}px`,
    "--material-frame-image": `url("${frame.path}")`,
    "--material-frame-top": pct(top / frame.height), "--material-frame-left": pct(left / frame.width),
    "--material-frame-right": pct(1 - right / frame.width), "--material-frame-bottom": pct(1 - bottom / frame.height),
    "--material-frame-clip": frame.window.clip,
  } as CSSProperties;
}
