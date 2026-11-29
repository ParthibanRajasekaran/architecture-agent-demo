package com.example.orders.domain;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class OrderTest {

    @Test
    void totalsAllLines() {
        Order order = new Order("o-1", "c-1", List.of(
                new OrderLine("SKU-1", 2, 1_500),
                new OrderLine("SKU-2", 1, 250)));

        assertEquals(3_250, order.totalCents());
    }

    @Test
    void rejectsAnOrderWithoutLines() {
        assertThrows(IllegalArgumentException.class, () -> new Order("o-1", "c-1", List.of()));
    }
}
