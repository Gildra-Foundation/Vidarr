#include <cassert>
#include <memory>
#include <random>
#include <vector>
#include "logic.hpp"

struct node {
  int op, id;
  std::unique_ptr<node> left, right;
  std::vector<int>* log;
  int* state;
  bool success() {
    if (op==1) return left->success() && right->success();
    if (op==2) return left->success() || right->success();
    log->push_back(id);
    return (*state>>id)&1;
  }
};

int main() {
  std::mt19937 rng(6071);
  std::vector<int> log;
  int state;
  auto make = [&](auto& recur,int depth)->std::unique_ptr<node> {
    auto p=std::make_unique<node>();
    p->op=depth?1+rng()%2:0;
    p->id=rng()%16;
    p->state=&state;
    p->log=&log;
    if(depth) {
      p->left=recur(recur,depth-1);
      p->right=recur(recur,depth-1);
    }
    return p;
  };
  for(int i=1;i<=128;i++) {
    auto root=make(make,i%7);
    rotation_program<node> plan;
    plan.compile(root.get(),[](node* n){return n->op;},
      [](node* n){return n->left.get();},[](node* n){return n->right.get();});
    for(state=0;state<65536;state+=137) {
      log.clear();
      bool expected=root->success();
      auto sequence=log;
      log.clear();
      assert(plan.run()==expected && log==sequence);
    }
  }
}
