#include <initializer_list>
#include <cassert>
#include "available.hpp"
int main(){
  for(int now=-3;now<25;now++)
    for(int ready=-3;ready<25;ready++)
      for(int internal=-3;internal<25;internal++)
        for(int window=-1;window<=4;window++)
          for(bool owner:{false,true}){
            int checks=0;
            auto tolerance=[&](){++checks;return window;};
            bool allowed=(now>=ready || (owner && ready-window<=now)) && internal<=now;
            assert(allowed==available(now,ready,internal,owner,tolerance));
            assert(checks==int(owner && ready>now && internal<=now));
          }
}
