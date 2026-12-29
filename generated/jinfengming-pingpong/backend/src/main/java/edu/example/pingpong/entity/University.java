package edu.example.pingpong.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("universities")
public class University {
    @TableId(type = IdType.AUTO)
    private Long id;
    private String code;
    private String name;
    private String region;
    private String status;
    private LocalDateTime createdAt;
    private LocalDateTime updatedAt;
}
