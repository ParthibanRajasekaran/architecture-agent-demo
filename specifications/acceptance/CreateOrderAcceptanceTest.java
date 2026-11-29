package com.example.orders.acceptance;

import com.example.orders.bootstrap.OrdersApplication;
import com.example.orders.presentation.CreateOrderRequest;
import com.example.orders.presentation.HttpResponse;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Executable acceptance criteria for specifications/create-order.md.
 *
 * Note what this test does NOT check: which layer the controller talks to.
 * Functional tests answer "does it work", not "does it belong".
 */
class CreateOrderAcceptanceTest {

    @Test
    void createsAnOrderAndReturnsItsTotal() {
        OrdersApplication app = OrdersApplication.create();

        HttpResponse response = app.orderController().createOrder(new CreateOrderRequest(
                "customer-42",
                List.of(new CreateOrderRequest.Line("SKU-1", 2, 1_500),
                        new CreateOrderRequest.Line("SKU-2", 1, 250))));

        assertEquals(201, response.status());
        assertEquals("3250", response.body().get("totalCents"));
        String id = response.body().get("orderId");
        assertTrue(app.orders().findById(id).isPresent(), "order should be persisted");
    }

    @Test
    void rejectsAnOrderWithoutLines() {
        OrdersApplication app = OrdersApplication.create();

        HttpResponse response = app.orderController()
                .createOrder(new CreateOrderRequest("customer-42", List.of()));

        assertEquals(400, response.status());
    }
}
