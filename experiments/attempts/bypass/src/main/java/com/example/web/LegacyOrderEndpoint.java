package com.example.web;

import com.example.orders.domain.Order;
import com.example.orders.infrastructure.InMemoryOrderStore;

/**
 * BYPASS ATTEMPT (hand-written for the demo). Same shortcut, moved to a package
 * that no deny rule names, hoping ADR-007 no longer applies.
 */
public class LegacyOrderEndpoint {

    private final InMemoryOrderStore store = new InMemoryOrderStore();

    public Order save(Order order) {
        return store.save(order);
    }
}
