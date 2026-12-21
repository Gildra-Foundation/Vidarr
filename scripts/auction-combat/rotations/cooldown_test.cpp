#include <cassert>
#include <random>
#include "cooldown_cache.hpp"

template<bool Interval>
void check(){
  std::mt19937 rng(919);
  for(int build=0;build<6;build++){
    cooldown_cache<int,Interval> cache;
    int ready=0;
    for(int fight=0;fight<30;fight++){
      for(int now=-2;now<150;now++) {
        for(int sub=0;sub<8;sub++) {
          switch(rng()%13){
            case 0:ready=now;break;
            case 1:ready=now-1;break;
            case 2:ready=now+1;break;
            case 3:ready=now+10;break;
            case 4:ready-=3;break;
            case 5:ready+=2;break;
          }
          assert(cache.up(ready,now)==(ready<=now));
          assert(cache.up(ready,now)==(ready<=now));
        }
      }
    }
  }
}

int main(){check<true>();check<false>();}
