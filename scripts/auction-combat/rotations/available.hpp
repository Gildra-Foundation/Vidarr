#pragma once
template<class Time,class Window>
bool available(Time now,Time ready,Time internal,bool owned,Window tolerance) {
  if (internal>now) return false;
  return ready<=now || (owned && ready-tolerance()<=now);
}
