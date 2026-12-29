package edu.example.pingpong;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
@MapperScan("edu.example.pingpong.mapper")
public class PingpongApplication {
    public static void main(String[] args) {
        SpringApplication.run(PingpongApplication.class, args);
    }
}
