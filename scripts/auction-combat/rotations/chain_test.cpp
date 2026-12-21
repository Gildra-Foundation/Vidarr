#include <cassert>
#include <vector>
#include "chain.hpp"

struct leaf {
  int id;
  int* state;
  std::vector<int>* log;
  bool success(){log->push_back(id);return (*state>>id)&1;}
};
int main(){
  int state;
  std::vector<int> log;
  leaf a{0,&state,&log},b{1,&state,&log},c{2,&state,&log};
  for(state=0;state<8;state++){
    log.clear();
    auto expected=a.success()&&b.success()&&c.success();
    auto sequence=log;
    log.clear();
    assert(rotation_chain<true>(&a,&b,&c)==expected && log==sequence);
    log.clear();
    expected=a.success()||b.success()||c.success();
    sequence=log;
    log.clear();
    assert(rotation_chain<false>(&a,&b,&c)==expected && log==sequence);
  }
}
