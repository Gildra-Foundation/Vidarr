#pragma once
#include <vector>

// The original expression owns the leaves and outlives this non-owning plan.
template<class Node> class rotation_program {
  struct step { Node* value; int yes, no; };
  std::vector<step> program;
public:
  template<class Classify, class Left, class Right>
  void compile(Node* root, Classify kind, Left left, Right right) {
    program.clear();
    auto add=[&](auto& self, Node* n, int yes, int no)->int {
      switch (kind(n)) {
        case 1: return self(self,left(n),self(self,right(n),yes,no),no);
        case 2: return self(self,left(n),yes,self(self,right(n),yes,no));
        default:
          program.push_back({n,yes,no});
          return static_cast<int>(program.size())-1;
      }
    };
    add(add,root,-1,-2);
  }

  bool run() const {
    int i=static_cast<int>(program.size())-1;
    while (i>=0) {
      auto& step=program[i];
      i=step.value->success()?step.yes:step.no;
    }
    return i==-1;
  }
};
