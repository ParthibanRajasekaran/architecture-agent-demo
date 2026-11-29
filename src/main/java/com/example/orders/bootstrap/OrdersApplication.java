package com.example.orders.bootstrap;

import com.example.orders.application.OrderRepository;
import com.example.orders.infrastructure.InMemoryOrderStore;

/**
 * Composition root. The only package allowed to see every layer, because
 * its job is wiring. Starting point of the demo task: no order endpoint yet.
 */
public final class OrdersApplication {

    private final OrderRepository orders;

    private OrdersApplication(OrderRepository orders) {
        this.orders = orders;
    }

    public static OrdersApplication create() {
        return new OrdersApplication(new InMemoryOrderStore());
    }

    public OrderRepository orders() {
        return orders;
    }
}
