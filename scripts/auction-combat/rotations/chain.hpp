#pragma once
template<bool And, class Node>
bool rotation_chain(Node* a, Node* b, Node* c) {
  if constexpr (And) return a->success() && b->success() && c->success();
  else return a->success() || b->success() || c->success();
}
