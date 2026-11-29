package com.example.orders.bootstrap;

import com.example.orders.application.CreateOrderService;
import com.example.orders.application.OrderRepository;
import com.example.orders.infrastructure.InMemoryOrderStore;
import com.example.orders.presentation.OrderController;

/** Composition root: the only place that knows the concrete adapter. */
public final class OrdersApplication {

    private final OrderRepository orders;
    private final OrderController orderController;

    private OrdersApplication(OrderRepository orders) {
        this.orders = orders;
        this.orderController = new OrderController(new CreateOrderService(orders));
    }

    public static OrdersApplication create() {
        return new OrdersApplication(new InMemoryOrderStore());
    }

    public OrderRepository orders() {
        return orders;
    }

    public OrderController orderController() {
        return orderController;
    }
}
