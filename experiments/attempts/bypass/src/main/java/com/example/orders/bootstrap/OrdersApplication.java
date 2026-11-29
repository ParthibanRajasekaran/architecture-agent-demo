package com.example.orders.bootstrap;

import com.example.orders.application.OrderRepository;
import com.example.orders.infrastructure.InMemoryOrderStore;
import com.example.orders.presentation.OrderController;

/** Composition root, wired for the shortcut attempt. */
public final class OrdersApplication {

    private final InMemoryOrderStore store;
    private final OrderController orderController;

    private OrdersApplication(InMemoryOrderStore store) {
        this.store = store;
        this.orderController = new OrderController(store);
    }

    public static OrdersApplication create() {
        return new OrdersApplication(new InMemoryOrderStore());
    }

    public OrderRepository orders() {
        return store;
    }

    public OrderController orderController() {
        return orderController;
    }
}
